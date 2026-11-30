#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification suite for Mask Abilities Phase 2.

Exercises real Asar-assembled 65816 ROM bytes for:
  1. Allocation contracts & bank bounds ($7ECF60..$7ECF8F WRAM, Bank $6E tail,
     FormAbilities_ClearAll 48-byte zeroing).
  2. Dispatch & X-button ownership: ItemBindings_MapPress suppresses map X for
     forms $01..$04 while preserving Human ($00) and Minish ($05);
     MaskBinding_Tick invokes FormAbilities_HandleXButton for $01..$04 with
     !CurrentMask intact; sword lockout for Wolf ($03) and Minish ($05).
  3. Wolf ($03): B Pounce Lunge Bite (Pose $13 -> $0E, Z-arc, +2px drag, 2-dmg
     bite hit, foliage cut, slash VFX) and X Howl & Scent Sense (1 MP, Pose $0B,
     40px stun, empty-MP buzz, live WolfDig_CacheTable Ranch beacon OAM).
  4. Zora ($02): Land X Electric Fin Barrier (2 MP, Pose $14 frame 0 ONLY, safe
     $037B ownership, 30px 1-dmg zap, 4 orbiting sparks), Swim X Aqua-Jet Surge
     ($5D==4 via FormAbilities_FrameTick, Pose $13, +2px drag), and !ZoraDiving
     / $55 Cape safety guards.
  5. Bunny Hood ($04): X Sprint Long-Leap (0 MP, Pose $1C, Z=12px arc re-applied
     in FormAnim_PoseOamHook against LinkState_Default reset, air boost, $86
     dust puffs, deep-water block).
  6. Minish ($05): B Scurry-Roll Tumble (zero sword leak, Pose $1B -> $1F,
     +2px/+1px drag, safe $037B dodge i-frames cleared at timer==4, $86 trail,
     Shrine of Origins MinishPortalTimer $40/$60 guard).
  7. Transition auto-cancellation (FormAction_AreaKey) across all Phase 2 forms.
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


class NmiDmaFixture(Fixture):
    """Fixture subclass that records PPU DMA transfers ($2116/$430x/$420B)."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.hw_regs: dict[int, int] = {}
        self.dma_transfers: list[tuple[int, int, int, bytes]] = []

    def read(self, a: int) -> int:
        lo = a & 0xFFFF
        if (a >> 16) in (0x00, 0x80) and (0x2100 <= lo <= 0x21FF or 0x4200 <= lo <= 0x43FF):
            return self.hw_regs.get(lo, 0)
        return super().read(a)

    def write(self, a: int, v: int) -> None:
        lo = a & 0xFFFF
        if (a >> 16) in (0x00, 0x80) and (0x2100 <= lo <= 0x21FF or 0x4200 <= lo <= 0x43FF):
            self.hw_regs[lo] = v & 0xFF
            if lo == 0x420B and (v & 0x01):
                vram_addr = self.hw_regs.get(0x2116, 0) | (self.hw_regs.get(0x2117, 0) << 8)
                src = (
                    self.hw_regs.get(0x4302, 0)
                    | (self.hw_regs.get(0x4303, 0) << 8)
                    | (self.hw_regs.get(0x4304, 0) << 16)
                )
                size = self.hw_regs.get(0x4305, 0) | (self.hw_regs.get(0x4306, 0) << 8)
                if size == 0:
                    size = 0x10000
                pc = ((src >> 16) & 0x7F) * 0x8000 + (src & 0x7FFF)
                self.dma_transfers.append((vram_addr, src, size, bytes(self.rom[pc : pc + size])))
                self.hw_regs[0x420B] = 0
            return
        super().write(a, v)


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


class MaskAbilitiesPhase2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path, cls.sym_path = _resolve_rom_and_sym()
        cls.rom = cls.rom_path.read_bytes()
        cls.syms = _parse_sym(cls.sym_path)
        cls.lib = load_lakesnes_lib(lakesnes=find_lakesnes(), cpu_cls=Cpu)

    def _sym(self, name: str) -> int:
        addr = self.syms.get(f"Oracle_{name}", self.syms.get(name))
        self.assertIsNotNone(addr, f"Missing symbol {name}")
        return addr

    def _fx(self, area: int = 0x23, room: int = 0x00, indoor: int = 0x00) -> Fixture:
        f = Fixture(self.lib, self.rom, self.syms)
        f.put(0x10, 0x09 if indoor == 0 else 0x07)
        f.put(0x11, 0x00)
        f.put(0x1B, indoor)
        f.put(0x8A, area)
        f.put(0xA0, room)
        f.put(0xEE, 0x00)
        f.word(0x20, 0x0200)
        f.word(0x22, 0x0200)
        f.word(0xE8, 0x0180)
        f.word(0xE2, 0x0180)
        f.put(0x24, 0xFF)
        f.put(0x25, 0xFF)
        f.put(self._sym("FormAction_AreaKey"), indoor ^ area ^ room)
        f.put(self._sym("FormAnim_Pose"), 0xFF)
        f.word(0x0FE2, 0x01D0)
        f.word(0x0FE4, 0x0000)
        return f

    @staticmethod
    def _word16(f: Fixture, addr: int) -> int:
        return f.get(addr) | (f.get(addr + 1) << 8)

    def _run_oam_hook(self, f: Fixture, y_pose: int = 0x00) -> dict[str, int]:
        alloc_calls = {"B": [], "C": []}
        oam_slots: list[dict[str, int]] = []

        def _clobber_and_set(fx: Fixture, region: str, low_base: int, hi_base: int) -> None:
            req = fx.cpu.a & 0xFF
            alloc_calls[region].append(req)
            # Exact $0DBB0A clobber contract: STA $0E, STZ $0F, wraparound STY $0C : STZ $0D
            fx.put(0x0E, req)
            fx.put(0x0F, 0x00)
            fx.put(0x0C, 0x04)
            fx.put(0x0D, 0x00)
            fx.word(0x90, low_base)
            fx.word(0x92, hi_base)

        def stub_alloc_b(fx: Fixture) -> None:
            _clobber_and_set(fx, "B", 0x09D0, 0x0A54)

        def stub_alloc_c(fx: Fixture) -> None:
            _clobber_and_set(fx, "C", 0x0800, 0x0A20)

        res = _run_until(
            f,
            self._sym("FormAnim_PoseOamHook"),
            db=0x0D,
            y=y_pose,
            jsl_stubs={
                0x0DBA84: stub_alloc_b,
                0x0DBA88: stub_alloc_c,
            },
        )
        self.assertEqual(res, "RETURN")
        # Verify EVERY emitted hi-table byte strictly masks bits 2..7 (0xFC == 0)!
        bases = {"B": (0x09D0, 0x0A54), "C": (0x0800, 0x0A20)}
        for reg, reqs in alloc_calls.items():
            low_b, hi_b = bases[reg]
            for req in reqs:
                n_slots = req // 4
                for i in range(n_slots):
                    hi = f.get(hi_b + i)
                    self.assertEqual(
                        hi & 0xFC,
                        0x00,
                        f"Region {reg} slot {i} hi-table leaked upper bits: {hi:#04x}",
                    )
                    oam_slots.append({
                        "reg": reg,
                        "x": f.get(low_b + i * 4),
                        "y": f.get(low_b + i * 4 + 1),
                        "tile": f.get(low_b + i * 4 + 2),
                        "attr": f.get(low_b + i * 4 + 3),
                        "hi": hi,
                    })
        return {"alloc": alloc_calls, "slots": oam_slots, "y": f.cpu.y & 0xFF, "dp02": f.get(0x02)}

    def test_allocation_and_clear_all_48_bytes(self) -> None:
        self.assertEqual(self._sym("FormAbilities_WramStart"), 0x7ECF60)
        self.assertEqual(self._sym("WolfPounce_Timer"), 0x7ECF7A)
        self.assertEqual(self._sym("MinishScurry_Dir"), 0x7ECF87)
        self.assertEqual(self._sym("FormAbilities_WramEnd"), 0x7ECF90)
        self.assertEqual(self._sym("FormAbilities_Bank6EStart"), 0x6EE000)
        self.assertLessEqual(self._sym("FormAbilities_Bank6EEnd"), 0x6F0000)
        self.assertLessEqual(self._sym("AbyssGbc_ItemsFx_Bank6EEnd"), 0x6EE000)

        f = self._fx()
        try:
            for off in range(48):
                f.put(0x7ECF60 + off, 0x77)
            f.put(self._sym("FormAnim_Flags"), 0x06)  # bits 1+2 owned
            f.put(0x037B, 0x01)
            res = _run_until(f, self._sym("FormAbilities_ClearAll"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(0x7ECF60), 0xFF)
            area_off = self._sym("FormAction_AreaKey") - 0x7ECF60
            for off in range(1, 48):
                expected = 0x23 if off == area_off else 0x00
                self.assertEqual(f.get(0x7ECF60 + off), expected, f"offset +{off} not cleared")
            self.assertEqual(f.get(0x037B), 0x00)
        finally:
            f.close()

    def test_map_press_and_mask_binding_dispatch(self) -> None:
        f = self._fx()
        try:
            # $01..$04 must suppress native field map X ($40 -> $00)
            for form in (0x01, 0x02, 0x03, 0x04):
                f.put(0x02B2, form)
                f.put(0xF6, 0x40)
                res = _run_until(f, self._sym("ItemBindings_MapPress"), db=0x02)
                self.assertEqual(res, "RETURN")
                self.assertEqual(f.cpu.a & 0xFF, 0x00, f"Form ${form:02X} leaked field map X")

            # $00 without X binding must still open field map ($40)
            f.put(0x02B2, 0x00)
            f.put(0xF6, 0x40)
            f.put(self._sym("ItemBindingSavedVersion"), 0x00)
            res = _run_until(f, self._sym("ItemBindings_MapPress"), db=0x02)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.a & 0xFF, 0x40)

            # $05 Minish without X binding also preserves field map ($40)
            f.put(0x02B2, 0x05)
            f.put(0xF6, 0x40)
            res = _run_until(f, self._sym("ItemBindings_MapPress"), db=0x02)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.a & 0xFF, 0x40)

            # MaskBinding_Tick dispatches Bunny X ($04) cleanly and preserves action $10
            f.put(0x02B2, 0x04)
            f.put(0xF6, 0x40)
            res = _run_until(
                f,
                self._sym("MaskBinding_Tick"),
                db=0x07,
                jsl_stubs={
                    self._sym("Bombchu_Tick"): lambda fx: None,
                    self._sym("SwitchHook_Tick"): lambda fx: None,
                    self._sym("GaroMask_Tick"): lambda fx: None,
                    self._sym("ExtraMasks_YActionTick"): lambda fx: None,
                    self._sym("MaskBinding_MigrateSelection"): lambda fx: None,
                    self._sym("HUD_RefreshLong"): lambda fx: None,
                },
            )
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(self._sym("BunnyHop_Timer")), 16)
            self.assertEqual(f.get(0x0303), 0x10)
        finally:
            f.close()

    def test_wolf_pounce_bite_howl_and_live_scent_beacon(self) -> None:
        # Spawn at Ranch Area 0x00 right beside WolfDig_CacheTable Ranch entry ($0130, $0090)
        f = self._fx(area=0x00, room=0x00, indoor=0x00)
        try:
            f.put(0x02B2, 0x03)    # Wolf Mask
            f.put(0x2F, 0x06)      # Facing Right
            f.word(0x22, 0x0110)   # LinkX (32px West of Ranch cache)
            f.word(0x20, 0x0090)   # LinkY
            f.word(0xE2, 0x00A0)   # CamX
            f.word(0xE8, 0x0020)   # CamY
            f.put(0x7EF36E, 0x02)  # 2 MP
            f.put(0x7EF3A0, 0x00)  # WolfDigFlags: Ranch cache uncollected

            # Enemy ahead (+10px right => 0x011A, 0x0090) + behind enemy untouched
            f.put(0x0DD0 + 0, 0x09)
            f.put(0x0E50 + 0, 0x04)  # 4 HP -> 2 HP after Pounce bite
            f.put(0x0D10 + 0, 0x1E)
            f.put(0x0D30 + 0, 0x01)  # X = 0x011E (4px from forward probe 0x011A)
            f.put(0x0D00 + 0, 0x90)
            f.put(0x0D20 + 0, 0x00)

            f.put(0x0DD0 + 1, 0x09)
            f.put(0x0E50 + 1, 0x04)
            f.put(0x0D10 + 1, 0xD0)  # X = 0x00D0 (behind Wolf, must miss)
            f.put(0x0D30 + 1, 0x00)
            f.put(0x0D00 + 1, 0x90)
            f.put(0x0D20 + 1, 0x00)

            # B press -> Sword lockout ($10) + Wolf Pounce + bush cut probe
            f.put(0xF4, 0x80)
            f.put(0x3B, 0x00)
            res = _run_until(
                f,
                self._sym("LinkItem_CheckForSwordSwing_Masks"),
                db=0x07,
                jsl_stubs={self._sym("DekuLink_SpinOrRecoil"): lambda fx: None},
            )
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.a & 0xFF, 0x10, "Wolf B must never leak sword")
            self.assertEqual(f.get(self._sym("WolfPounce_Timer")), 14)
            self.assertEqual(f.get(self._sym("WolfPounce_CD")), 22)
            self.assertEqual(f.get(self._sym("FormAnim_Pose")), 0x1C)
            self.assertEqual(f.get(0x0B7C), 0x02)  # +2px Right drag
            self.assertEqual(f.get(0x0E50 + 0), 0x02)  # 2 dmg dealt
            self.assertEqual(f.get(0x0E50 + 1), 0x04)  # behind untouched

            # Verify Pose $1C (frames 0..2) -> $0E (frame 1), Z-arc restore, and 16x16 tile $07 claw OAM
            poses = []
            max_z = 0
            claw_slots = []
            for _ in range(14):
                f.word(0x0B7C, 0)
                f.word(0x0B7E, 0)
                res = _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
                self.assertEqual(res, "RETURN")
                # Simulate LinkState_Default overwriting $24/$25=$FF before OAM
                f.put(0x24, 0xFF)
                f.put(0x25, 0xFF)
                oam = self._run_oam_hook(f, y_pose=0x00)
                t = f.get(self._sym("WolfPounce_Timer"))
                if t > 0:
                    poses.append(oam["y"])
                    max_z = max(max_z, f.get(0x24))
                    self.assertEqual(oam["alloc"]["C"], [4], "Wolf Pounce must allocate 1 Region C 16x16 claw slot")
                    claw = [s for s in oam["slots"] if s["reg"] == "C"][0]
                    self.assertEqual(claw["tile"], 0x07)
                    self.assertEqual(claw["hi"] & 0x02, 0x02)
                    self.assertEqual(claw["attr"] & 0xCE, 0x04)  # Right: Pal 2 ($04), no H/V flip
                    claw_slots.append(claw)
            self.assertIn(0x1C, poses)
            self.assertIn(0x0E, poses)
            self.assertNotIn(0x13, poses)
            self.assertEqual(max_z, 5)
            self.assertGreaterEqual(len(claw_slots), 10)
            self.assertEqual(f.get(self._sym("WolfPounce_Timer")), 0)
            self.assertEqual(f.get(self._sym("FormAnim_Pose")), 0xFF)

            # X press -> Howl (1 MP, Pose $1E frame 0, 40px stun, WolfScent_Timer=180)
            f.put(0x0E50 + 1, 0x04)
            f.put(0x0DD0 + 1, 0x09)
            f.put(0x0D10 + 1, 0xF8)  # 24px West
            f.put(0xF6, 0x40)
            res = _run_until(f, self._sym("FormAbilities_HandleXButton"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(0x7EF36E), 0x01)
            self.assertEqual(f.get(self._sym("WolfHowl_Timer")), 24)
            self.assertEqual(f.get(self._sym("WolfScent_Timer")), 180)
            self.assertEqual(f.get(self._sym("FormAnim_Pose")), 0x1E)
            self.assertEqual(f.get(self._sym("FormAnim_Frame")), 0x00)
            self.assertEqual(f.get(0x0DD0 + 1), 0x0B)  # stunned!

            # OAM emits both 2x 16x16 twin sonic ripples ($07, 8B) + 2-slot Ranch dig beacon ($C7/$80, 8B)
            oam = self._run_oam_hook(f, y_pose=0x00)
            self.assertEqual(oam["alloc"]["C"], [8, 8])
            c_slots = [s for s in oam["slots"] if s["reg"] == "C"]
            # Remember second alloc reuses stub_alloc_c base in unit harness, check both individually too:
            f.put(self._sym("WolfScent_Timer"), 0)
            howl_only = self._run_oam_hook(f, y_pose=0x00)
            self.assertEqual(howl_only["alloc"]["C"], [8])
            h_slots = [s for s in howl_only["slots"] if s["reg"] == "C"]
            self.assertEqual([(s["tile"], s["hi"] & 0x02, s["attr"] & 0xCE) for s in h_slots], [
                (0x07, 0x02, 0x04),   # Left (( normal Pal 2
                (0x07, 0x02, 0x44),   # Right )) H-flipped Pal 2
            ])
            f.put(self._sym("WolfScent_Timer"), 180)

            # Wolf on-screen at LinkX=0x0020 (CamX=0x0000), cache at $0130 off-screen -> 1-slot compass ($C7/$80, 4B)
            f.put(self._sym("WolfHowl_Timer"), 0)
            f.word(0x22, 0x0020)
            f.word(0xE2, 0x0000)
            oam = self._run_oam_hook(f, y_pose=0x00)
            self.assertEqual(oam["alloc"]["C"], [4])
            scent_s = [s for s in oam["slots"] if s["reg"] == "C"][0]
            self.assertIn(scent_s["tile"], (0xC7, 0x80))
            self.assertIn(scent_s["attr"] & 0x0E, (0x02, 0x04))
            self.assertEqual(scent_s["hi"] & 0x02, 0x00)

            # Collect Ranch cache -> emits 1-slot fallback sniff glint ($C7/$80, 4B)
            f.put(0x7EF3A0, 0x01)
            f.word(0x22, 0x0110)
            f.word(0xE2, 0x00A0)
            oam = self._run_oam_hook(f, y_pose=0x00)
            self.assertEqual(oam["alloc"]["C"], [4])
            sniff_s = [s for s in oam["slots"] if s["reg"] == "C"][0]
            self.assertIn(sniff_s["tile"], (0xC7, 0x80))
            self.assertEqual(sniff_s["hi"] & 0xFC, 0x00)

            # Insufficient MP test on Wolf X
            f.put(0x7EF36E, 0x00)
            f.put(self._sym("FormAction_Cooldown"), 0x00)
            f.put(0xF6, 0x40)
            f.put(0x012E, 0x00)
            res = _run_until(f, self._sym("FormAbilities_HandleXButton"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(0x012E), 0x3C)
        finally:
            f.close()

    def test_zora_electric_barrier_swim_surge_and_dive_safety(self) -> None:
        f = self._fx()
        try:
            f.put(0x02B2, 0x02)    # Zora Mask
            f.put(0x0AAB, 0x00)    # !ZoraDiving = 0
            f.put(0x7EF36E, 0x06)  # 6 MP
            f.put(0x0DD0 + 0, 0x09)
            f.put(0x0E50 + 0, 0x03)
            f.put(0x0D10 + 0, 0x10)
            f.put(0x0D30 + 0, 0x02)  # +16px East
            f.put(0x0D00 + 0, 0x00)
            f.put(0x0D20 + 0, 0x02)

            # 1. Land X -> Pose $14 Frame 0 ONLY (wpn/shld=$FF), 2 MP spent, $037B owned
            f.put(0x5D, 0x00)
            f.put(0xF6, 0x40)
            res = _run_until(f, self._sym("FormAbilities_HandleXButton"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(0x7EF36E), 0x04)
            self.assertEqual(f.get(self._sym("ZoraBarrier_Timer")), 36)
            self.assertEqual(f.get(self._sym("ZoraBarrier_CD")), 48)
            self.assertEqual(f.get(self._sym("FormAnim_Pose")), 0x14)
            self.assertEqual(f.get(self._sym("FormAnim_Frame")), 0x00)
            self.assertEqual(f.get(0x037B), 0x01)
            self.assertEqual(f.get(self._sym("FormAnim_Flags")) & 0x02, 0x02)
            self.assertEqual(f.get(0x0E50 + 0), 0x02)  # 1 dmg zapped!

            oam = self._run_oam_hook(f, y_pose=0x00)
            self.assertEqual(oam["y"], 0x14)
            self.assertEqual(oam["dp02"], 0x00)
            self.assertEqual(oam["alloc"]["C"], [16])  # 4 orbiting stars ($B7/$80)
            z_slots = [s for s in oam["slots"] if s["reg"] == "C"]
            self.assertEqual(len(z_slots), 4)
            self.assertIn(z_slots[0]["tile"], (0xB7, 0x80))
            self.assertIn(z_slots[0]["attr"] & 0x0E, (0x02, 0x04))

            # Tick all 36 frames -> Pose $14 ends cleanly at 10, $037B restores at 36
            for i in range(36):
                res = _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
                self.assertEqual(res, "RETURN")
                if f.get(self._sym("FormAnim_Timer")) > 0:
                    self.assertEqual(f.get(self._sym("FormAnim_Pose")), 0x14)
                    self.assertEqual(f.get(self._sym("FormAnim_Frame")), 0x00)
            self.assertEqual(f.get(self._sym("ZoraBarrier_Timer")), 0)
            self.assertEqual(f.get(0x037B), 0x00)
            self.assertEqual(f.get(self._sym("FormAnim_Flags")) & 0x02, 0x00)

            # 2. Surface Swim X via FormAbilities_FrameTick ($5D==4, MaskBinding_Tick bypassed)
            f.put(self._sym("ZoraBarrier_CD"), 0x00)
            f.put(0x5D, 0x04)
            f.put(0x2F, 0x00)  # Facing Up
            f.put(0xF6, 0x40)
            f.word(0x0B7E, 0)
            res = _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(0x7EF36E), 0x02)
            self.assertEqual(f.get(self._sym("ZoraBarrier_Timer")), 35)  # started 36 & ticked 1
            self.assertEqual(f.get(self._sym("ZoraSurge_Timer")), 13)
            self.assertEqual(f.get(self._sym("FormAnim_Pose")), 0x13)
            self.assertEqual(self._word16(f, 0x0B7E), 0xFFFE)  # -2px Up Aqua-Jet Surge!

            # 3. Pressing Y to dive (!ZoraDiving=1) mid-barrier releases bit 1 WITHOUT zeroing $037B
            f.put(0x0AAB, 0x01)
            f.put(0x037B, 0x01)
            res = _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(self._sym("ZoraBarrier_Timer")), 0)
            self.assertEqual(f.get(self._sym("FormAnim_Flags")) & 0x02, 0x00)
            self.assertEqual(f.get(0x037B), 0x01, "Diving must retain $037B=1")

            # 4. Diving blocks X altogether
            f.put(self._sym("ZoraBarrier_CD"), 0x00)
            f.put(0xF6, 0x40)
            f.put(0x7EF36E, 0x04)
            res = _run_until(f, self._sym("FormAbilities_HandleXButton"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(0x7EF36E), 0x04)
            self.assertEqual(f.get(self._sym("ZoraBarrier_Timer")), 0)

            # 5. Pre-existing $037B / $55 Cape is never clobbered on ZoraBarrier finish
            f.put(0x0AAB, 0x00)
            f.put(0x5D, 0x00)
            f.put(0x55, 0x01)
            f.put(0x037B, 0x01)
            f.put(0xF6, 0x40)
            res = _run_until(f, self._sym("FormAbilities_HandleXButton"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(self._sym("FormAnim_Flags")) & 0x02, 0x00)
            for _ in range(36):
                _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
            self.assertEqual(f.get(0x037B), 0x01)
        finally:
            f.close()

    def test_bunny_hood_long_leap_and_minish_scurry(self) -> None:
        f = self._fx()
        try:
            # --- Bunny Hood X Long-Leap ---
            f.put(0x02B2, 0x04)  # Bunny Hood
            f.put(0x5D, 0x00)
            f.put(0x2F, 0x02)    # Facing Down
            f.put(0xF0, 0x01)    # Holding Right mid-leap
            f.put(0xF6, 0x40)    # Fresh X
            res = _run_until(f, self._sym("FormAbilities_HandleXButton"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(self._sym("BunnyHop_Timer")), 16)
            self.assertEqual(f.get(self._sym("BunnySprint_Speed")), 1)
            self.assertEqual(f.get(self._sym("FormAnim_Pose")), 0x1C)

            max_z = 0
            dragged_right = False
            bunny_tiles = {}
            for _ in range(16):
                f.word(0x0B7C, 0)
                f.word(0x0B7E, 0)
                res = _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
                self.assertEqual(res, "RETURN")
                if self._word16(f, 0x0B7C) == 1:
                    dragged_right = True
                f.put(0x24, 0xFF)
                f.put(0x25, 0xFF)
                oam = self._run_oam_hook(f, y_pose=0x00)
                t = f.get(self._sym("BunnyHop_Timer"))
                if t > 0:
                    max_z = max(max_z, f.get(0x24))
                    self.assertEqual(oam["y"], 0x1C)
                    if t >= 11 or t <= 3:
                        self.assertEqual(oam["alloc"]["B"], [8])
                        bs = [s for s in oam["slots"] if s["reg"] == "B"]
                        self.assertEqual(bs[0]["hi"] & 0x02, 0x00)
                        self.assertEqual(bs[1]["hi"] & 0x02, 0x00)
                        self.assertEqual(bs[0]["attr"] & 0x4E, 0x04)  # Left normal Pal 2
                        self.assertEqual(bs[1]["attr"] & 0x4E, 0x44)  # Right H-flip Pal 2
                        bunny_tiles[t] = bs[0]["tile"]
                    else:
                        self.assertEqual(oam["alloc"]["B"], [])
            self.assertEqual(bunny_tiles.get(15), 0xA9)
            self.assertEqual(bunny_tiles.get(12), 0xCF)
            self.assertEqual(bunny_tiles.get(11), 0xDF)
            self.assertEqual(bunny_tiles.get(3), 0xA9)
            self.assertEqual(bunny_tiles.get(2), 0xCF)
            self.assertEqual(bunny_tiles.get(1), 0xDF)
            self.assertEqual(max_z, 12)
            self.assertTrue(dragged_right)
            self.assertEqual(f.get(self._sym("BunnyHop_Timer")), 0)
            self.assertEqual(f.get(self._sym("BunnySprint_Speed")), 0)
            self.assertEqual(f.get(0x24), 0xFF)  # OAM hook leaves ground untouched after finish

            # Deep water blocks Bunny Long-Leap
            f.put(self._sym("BunnyHop_CD"), 0x00)
            f.put(0x0345, 0x01)
            f.put(0xF6, 0x40)
            res = _run_until(f, self._sym("FormAbilities_HandleXButton"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(self._sym("BunnyHop_Timer")), 0)

            # --- Minish B Scurry-Roll Tumble ---
            f.put(0x0345, 0x00)
            f.put(0x02B2, 0x05)  # Minish Form
            f.put(0x2F, 0x04)    # Facing Left
            f.put(0x07EC, 0x00)  # MinishPortalTimer clear

            # Shrine of Origins hop gap ($60) blocks scurry cleanly
            f.put(0x07EC, 0x60)
            f.put(0xF4, 0x80)
            res = _run_until(f, self._sym("LinkItem_CheckForSwordSwing_Masks"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.a & 0xFF, 0x10)
            self.assertEqual(f.get(self._sym("MinishScurry_Timer")), 0)

            # Normal Minish Scurry-Roll launches cleanly
            f.put(0x07EC, 0x00)
            f.put(0xF4, 0x80)
            f.word(0x0B7C, 0)
            res = _run_until(f, self._sym("LinkItem_CheckForSwordSwing_Masks"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.a & 0xFF, 0x10)
            self.assertEqual(f.get(self._sym("MinishScurry_Timer")), 14)
            self.assertEqual(self._word16(f, 0x0B7C), 0xFFFE)  # -2px Left burst
            self.assertEqual(f.get(0x037B), 0x01)    # dodge i-frames active

            poses = []
            saw_drop_before_end = False
            for _ in range(14):
                res = _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
                self.assertEqual(res, "RETURN")
                t = f.get(self._sym("MinishScurry_Timer"))
                if t > 0:
                    poses.append(f.get(self._sym("FormAnim_Pose")))
                    if t <= 4 and f.get(0x037B) == 0:
                        saw_drop_before_end = True
                    oam = self._run_oam_hook(f, y_pose=0x00)
                    if t >= 4:
                        self.assertEqual(oam["alloc"]["B"], [4])
            self.assertIn(0x1B, poses)
            self.assertIn(0x1F, poses)
            self.assertTrue(saw_drop_before_end)
            self.assertEqual(f.get(0x037B), 0x00)
            self.assertEqual(f.get(self._sym("FormAnim_Pose")), 0xFF)
        finally:
            f.close()

    def test_area_transition_cancels_all_phase2_state(self) -> None:
        f = self._fx(area=0x23, room=0x00, indoor=0x00)
        try:
            f.put(self._sym("WolfPounce_Timer"), 8)
            f.put(self._sym("WolfHowl_Timer"), 12)
            f.put(self._sym("WolfScent_Timer"), 90)
            f.put(self._sym("ZoraBarrier_Timer"), 20)
            f.put(self._sym("ZoraSurge_Timer"), 6)
            f.put(self._sym("BunnyHop_Timer"), 10)
            f.put(self._sym("BunnySprint_Speed"), 1)
            f.put(self._sym("MinishScurry_Timer"), 9)
            f.put(self._sym("FormAnim_Pose"), 0x1C)
            f.put(self._sym("FormAnim_Flags"), 0x06)
            f.put(0x037B, 0x01)
            f.put(0x24, 0x0A)
            f.put(0x8A, 0x24)  # transition to next area!

            res = _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
            self.assertEqual(res, "RETURN")
            for name in (
                "WolfPounce_Timer",
                "WolfHowl_Timer",
                "WolfScent_Timer",
                "ZoraBarrier_Timer",
                "ZoraSurge_Timer",
                "BunnyHop_Timer",
                "BunnySprint_Speed",
                "MinishScurry_Timer",
                "FormAnim_Flags",
            ):
                self.assertEqual(f.get(self._sym(name)), 0x00, f"{name} not cancelled")
            self.assertEqual(f.get(self._sym("FormAnim_Pose")), 0xFF)
            self.assertEqual(f.get(0x037B), 0x00)
            self.assertEqual(f.get(0x24), 0x00)
        finally:
            f.close()

    def test_wolf_nmi_upload_vram07(self) -> None:
        vfx_bin = (ROOT / "Masks/gfx/wolf_vfx.4bpp").read_bytes()
        self.assertEqual(len(vfx_bin), 0x300)
        nmi_entry = self._sym("FormAbilities_NmiUpload")
        gust_nmi = self._sym("GustJar_NmiUpload")

        # 1. Inactive / wrong mask / Gust Jar active -> 0 Wolf VRAM $4070/$4170 transfers, A/X/Y preserved
        for mask_id, pounce_t, howl_t, gust_s, use_gust in (
            (0x00, 10, 0, 0, False),
            (0x03, 0, 0, 0, False),
            (0x03, 10, 0, 1, True),
        ):
            fx = NmiDmaFixture(self.lib, self.rom, self.syms)
            try:
                fx.put(0x10, 0x09)
                fx.put(0x02B2, mask_id)
                fx.put(self._sym("WolfPounce_Timer"), pounce_t)
                fx.put(self._sym("WolfHowl_Timer"), howl_t)
                fx.put(0x0273, gust_s)
                res = _run_until(
                    fx,
                    gust_nmi if use_gust else nmi_entry,
                    db=0x00,
                    x16=True,
                    a=0x5A,
                    x=0x1234,
                    y=0x5678,
                )
                self.assertEqual(res, "RETURN")
                if use_gust:
                    self.assertNotIn(0x4070, [t[0] for t in fx.dma_transfers])
                    self.assertNotIn(0x4170, [t[0] for t in fx.dma_transfers])
                else:
                    self.assertEqual(fx.dma_transfers, [])
                self.assertEqual((fx.cpu.a & 0xFF, fx.cpu.x, fx.cpu.y), (0x5A, 0x1234, 0x5678))
            finally:
                fx.close()

        # 2. All 6 frames (0..5) via full GustJar_NmiUpload chain stream exact 128 B into $4070/$4170
        cases = [
            # (label, facing_dir, pounce_t, howl_t, exp_frame)
            ("side_claw_onset", 0x06, 12, 0, 0),
            ("side_claw_sweep", 0x04, 6, 0, 1),
            ("vert_claw_onset", 0x02, 10, 0, 2),
            ("vert_claw_sweep", 0x00, 7, 0, 3),
            ("howl_early", 0x02, 0, 18, 4),
            ("howl_expanded", 0x02, 0, 8, 5),
        ]
        for label, dir_v, pounce_t, howl_t, exp_frame in cases:
            with self.subTest(nmi=label):
                fx = NmiDmaFixture(self.lib, self.rom, self.syms)
                try:
                    fx.put(0x10, 0x09)
                    fx.put(0x02B2, 0x03)
                    fx.put(0x0273, 0x00)
                    fx.put(self._sym("WolfPounce_Timer"), pounce_t)
                    fx.put(self._sym("WolfPounce_Dir"), dir_v)
                    fx.put(self._sym("WolfHowl_Timer"), howl_t)
                    fx.word(0x0ADC, 0xBEEF)
                    if any(k in self.syms for k in ("Oracle_Portal_VramLastOpen", "Portal_VramLastOpen")):
                        fx.put(self._sym("Portal_VramLastOpen"), 0xFF)
                    res = _run_until(fx, gust_nmi, db=0x00, x16=True, a=0x77, x=0xCAFE, y=0xBABE)
                    self.assertEqual(res, "RETURN")
                    self.assertEqual([t[0] for t in fx.dma_transfers], [0x4070, 0x4170])
                    self.assertEqual([t[2] for t in fx.dma_transfers], [64, 64])
                    uploaded = fx.dma_transfers[0][3] + fx.dma_transfers[1][3]
                    expected = vfx_bin[exp_frame * 128 : (exp_frame + 1) * 128]
                    self.assertEqual(uploaded, expected)
                    self.assertEqual(fx.hw_regs[0x4304], 0x7E)
                    self.assertEqual(fx.hw_regs[0x4302] | (fx.hw_regs[0x4303] << 8), 0xBEEF)
                    self.assertEqual((fx.cpu.a & 0xFF, fx.cpu.x, fx.cpu.y), (0x77, 0xCAFE, 0xBABE))
                finally:
                    fx.close()

    def test_wolf_dig_mole_mitts_hooks_and_mc_mask_sheets(self) -> None:
        """Verify WolfDig Mole Mitts ROM hooks ($0DAB6E/$0DA964/$00866D) and MC mask sheets."""
        from Scripts.Generate.build_mc_masks_art import decode_4bpp_cells

        # 1. Asset contracts: 28,672 B sheets, Frog parity, populated Mole Mitts R22 C0..C5
        wolf_bytes = (ROOT / "Masks" / "gfx" / "wolf_link.4bpp").read_bytes()
        bunny_bytes = (ROOT / "Masks" / "gfx" / "bunny_link.4bpp").read_bytes()
        mc_frog_bytes = (ROOT / "Data" / "graphics" / "link" / "mc_frog.4bpp").read_bytes()
        packed_frog_bytes = (ROOT / "Core" / "Generated" / "extra_masks" / "02_frog.4bpp").read_bytes()
        self.assertEqual(len(wolf_bytes), 28672)
        self.assertEqual(len(bunny_bytes), 28672)
        self.assertEqual(len(mc_frog_bytes), 28672)
        self.assertEqual(mc_frog_bytes, packed_frog_bytes)

        bunny_pal_addr = self._sym("bunny_palette")
        bunny_pal_pc = ((bunny_pal_addr >> 16) & 0x7F) * 0x8000 + (bunny_pal_addr & 0x7FFF)
        bunny_pal_words = [
            int.from_bytes(self.rom[bunny_pal_pc + i * 2 : bunny_pal_pc + i * 2 + 2], "little")
            for i in range(16)
        ]
        self.assertEqual(bunny_pal_words[4], 0x275E)
        self.assertEqual(bunny_pal_words[8], 0x0E58)

        wolf_cells = decode_4bpp_cells(wolf_bytes)
        for col in range(6):
            nz = sum(1 for y in range(16) for x in range(16) if wolf_cells[22][col][y][x] != 0)
            self.assertGreater(nz, 100, f"Wolf Mole Mitts cell R22C{col} unexpectedly sparse ({nz} px)")

        # 2. WolfDig_FilterShovelWeapon ($0DAB6E): suppress vanilla shovel weapon OAM iff Wolf + $037A==1
        filter_cases = [
            ("wolf_shovel_suppressed", 0x03, 0x01, 0x0DABC8),
            ("wolf_no_shovel", 0x03, 0x00, 0x0DAB72),
            ("human_shovel_allowed", 0x00, 0x01, 0x0DAB72),
            ("bunny_shovel_allowed", 0x04, 0x01, 0x0DAB72),
        ]
        for label, mask_id, act_id, exp_stop in filter_cases:
            with self.subTest(filter=label):
                fx = self._fx()
                try:
                    fx.put(0x02B2, mask_id)
                    fx.put(0x037A, act_id)
                    fx.word(0x02A4, 0x0000)
                    res = _run_until(
                        fx,
                        0x0DAB6E,
                        db=0x0D,
                        m16=True,
                        x16=True,
                        stop_addrs=(0x0DAB72, 0x0DABC8),
                    )
                    self.assertEqual(res & 0x7FFFFF, exp_stop)
                finally:
                    fx.close()

        # 3. WolfDig_ResolvePoseStep ($0DA964): Up->$0000, Down->$0005, Side/Human->vanilla $0D85FB,X
        for label, mask_id, pose_id, facing, step_idx, exp_word in [
            ("wolf_dig_up", 0x03, 0x0C, 0x00, 4, 0x0000),
            ("wolf_dig_down", 0x03, 0x0C, 0x02, 4, 0x0005),
            ("wolf_dig_side_passthrough", 0x03, 0x0C, 0x04, 4, None),
            ("human_dig_down_passthrough", 0x00, 0x0C, 0x02, 4, None),
            ("wolf_other_pose_passthrough", 0x03, 0x0E, 0x02, 4, None),
        ]:
            with self.subTest(pose=label):
                fx = self._fx()
                try:
                    fx.put(0x02B2, mask_id)
                    fx.put(0x0354, pose_id)
                    fx.put(0x2F, facing)
                    res = _run_until(
                        fx,
                        0x0DA964,
                        db=0x0D,
                        m16=True,
                        x16=True,
                        y=step_idx,
                        stop_addrs=(0x0DA969,),
                    )
                    self.assertEqual(res & 0x7FFFFF, 0x0DA969)
                    pc_tbl = ((0x0D) * 0x8000) + ((0x85FB + step_idx) & 0x7FFF)
                    vanilla = int.from_bytes(self.rom[pc_tbl : pc_tbl + 2], "little")
                    want = vanilla if exp_word is None else exp_word
                    self.assertEqual(fx.get(0x0E) | (fx.get(0x0F) << 8), want)
                finally:
                    fx.close()

        # 4. WolfDig_SelectBodyDma ($00866D): Down->$D800+min($0300,2)*$40, Up->$D8C0+min($0300,2)*$40
        for label, mask_id, pose_id, facing, anim_step, idx_x, exp_dma in [
            ("wolf_dig_down_f0", 0x03, 0x0C, 0x02, 0, 10, 0xD800),
            ("wolf_dig_down_f1", 0x03, 0x0C, 0x02, 1, 10, 0xD840),
            ("wolf_dig_down_f2", 0x03, 0x0C, 0x02, 2, 10, 0xD880),
            ("wolf_dig_down_clamp", 0x03, 0x0C, 0x02, 5, 10, 0xD880),
            ("wolf_dig_up_f0", 0x03, 0x0C, 0x00, 0, 10, 0xD8C0),
            ("wolf_dig_up_f1", 0x03, 0x0C, 0x00, 1, 10, 0xD900),
            ("wolf_dig_up_f2", 0x03, 0x0C, 0x00, 2, 10, 0xD940),
            ("wolf_dig_side_vanilla", 0x03, 0x0C, 0x06, 1, 10, None),
            ("human_dig_down_vanilla", 0x00, 0x0C, 0x02, 1, 10, None),
        ]:
            with self.subTest(body=label):
                fx = self._fx()
                try:
                    fx.put(0x02B2, mask_id)
                    fx.put(0x0354, pose_id)
                    fx.put(0x2F, facing)
                    fx.put(0x0300, anim_step)
                    res = _run_until(
                        fx,
                        0x00866D,
                        db=0x00,
                        m16=True,
                        x16=True,
                        x=idx_x,
                        stop_addrs=(0x008673,),
                    )
                    self.assertEqual(res & 0x7FFFFF, 0x008673)
                    pc_tbl = ((0x95F4 + idx_x) & 0x7FFF)
                    vanilla = int.from_bytes(self.rom[pc_tbl : pc_tbl + 2], "little")
                    want = vanilla if exp_dma is None else exp_dma
                    self.assertEqual(fx.get(0x0AD0) | (fx.get(0x0AD1) << 8), want)
                finally:
                    fx.close()


if __name__ == "__main__":
    unittest.main()
