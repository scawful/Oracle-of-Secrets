#!/usr/bin/env python3
"""Comprehensive static + real-ROM 65816 OAM audit suite for custom items & masks.

Verifies every OAM discipline invariant against the real assembled ROM
(including real vanilla $0683C7 OAM_ResetRegionBases and $0DBA80/$0DBA84/$0DBA88
OAM_AllocateFromRegionA/B/C routines — never mocked allocators):

  1. OAM Region Discipline:
     - Roc's Cape, Gust Jar, Portal Rod, Deku Stick, Col21 Items, Garo Glide,
       Extra Masks, and Form Abilities NEVER allocate unconditionally from Boss
       Region A ($0DBA80). (Only Tempest Harp Act 3 Pillar Batch 2 may use the
       free Region A tail strictly after Boss/Sprite OAM when Region C is full.)
     - Deku Stick allocates dynamically from bounded Region C ($0DBA88) with zero
       hardcoded $0810/$0814/$0A24/$0A25 slot clobbers.
  2. D8 Boss Room ($96) Full-Region-B & Overflow Protection:
     - When Region B is 100% full ($0FE2 = $0200, Cloud Pad / Gale Manta carrier
       in $09D0..$09EF), Roc's Cape Down, Gust Jar Up, Portal Rod Up, Garo Glide,
       Frog Tongue Up, and Form Abilities NEVER clobber carrier OAM tiles AND
       NEVER overflow past $09FF/$0A9F into $0AA0/$0AA1 (BGSET1).
     - When Region C is crowded/full ($0FE4 near/at $0030), Gust Jar, Portal Rod,
       Deku Stick, Beetle, Lens, Tempest Harp, Helix Beam, Helix Tempest, Ring FX,
       and Form Abilities NEVER overflow into Boss Region A ($0830..$08AF).
  3. OAM Hole Prevention:
     - When Link's finalized BG priority ($65) is $30 while floor $EE == $01,
       Region C drawers inherit $65 ($30), never emitting priority $10 ahead of Link.
  4. D8 Camera High-Byte Mismatch Immunity ($E3/$E9 != $23/$21):
     - Roc's Cape, Gust Jar (Held/Inhale/Halo/Wave), Jump Feather, Tap-Roll,
       Portal Rod (Hilt/Cue/Reticle), Deku Stick, Garo Glide, Form Abilities, and
       Goron Mask all stay visible at exact Link-relative coordinates, while genuine
       offscreen left (-20) still clips cleanly to Y=$F0 for FeatherFlip & TapRoll.
  5. High-Table ($0A20..$0A9F) Cleanliness & Screen-Edge Wraparound Guards:
     - Pre-dirtying $0A20..$0A9F with $FF proves every written OAM slot clears
       bits 2..7 cleanly (00/01/02/03 only, safe for $008602 unmasked ORA packing).
     - Beetle battery pips/boost trail, Lens glint, Deku Stick top/left edges,
       and Frog Tongue upward clip have zero 8-bit wraparound artifacts.
"""
from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Fixture  # noqa: E402


SENTINEL_0AA0 = bytes([0xA5, 0x5A, 0xC3, 0x3C, 0x99, 0x66])
BOSS_TILE_SENTINEL = 0x77
BOSS_Y_SENTINEL = 0x54
CARRIER_TILE_SENTINEL = 0x66
CARRIER_Y_SENTINEL = 0x72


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


def _strip_asm_comments(text: str) -> str:
    return "\n".join(line.split(";", 1)[0] for line in text.splitlines())


class OamAuditFixture(Fixture):
    """Real-ROM 65816 runner with live vanilla OAM region allocators (zero mocked stubs)."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs.clear()

    def set_word(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def get_word(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def run_jsl(
        self,
        entry: int,
        *,
        db: int = 0x0D,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        m16: bool = False,
        x16: bool = False,
        stop_addrs: tuple[int, ...] = (),
        limit: int = 80000,
    ) -> str | int:
        p = self.cpu
        p.k = entry >> 16
        p.pc = entry & 0xFFFF
        p.db = db
        p.dp = 0x0000
        p.a = a & 0xFFFF
        p.x = x & 0xFFFF
        p.y = y & 0xFFFF
        p.mf = not m16
        p.xf = not x16
        p.c = False

        sp = 0x01F0
        p.sp = sp
        # Return sentinel $00:0000 (RTL increments PC by 1 -> $00:0001)
        self.put(sp, 0x00)
        self.put(sp - 1, 0x00)
        self.put(sp - 2, 0x00)
        p.sp = sp - 3

        stop_set = set(stop_addrs)
        for addr in list(stop_set):
            stop_set.add(addr | 0x800000)
            stop_set.add(addr & 0x7FFFFF)

        for _ in range(limit):
            pc = (p.k << 16) | p.pc
            if pc == 0x000001:
                if p.sp != sp:
                    raise AssertionError(f"Stack imbalance at return: sp={p.sp:#06x} expected {sp:#06x}")
                if self.bad_writes:
                    raise AssertionError(f"Unexpected MMIO writes: {self.bad_writes[:6]}")
                return "RETURN"
            if pc in stop_set:
                if self.bad_writes:
                    raise AssertionError(f"Unexpected MMIO writes: {self.bad_writes[:6]}")
                return pc & 0x7FFFFF
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Exceeded {limit} opcodes at {(p.k << 16) | p.pc:#08x}")

    def init_oam_frame(
        self,
        *,
        d8_boss: bool = False,
        reg_c_used_slots: int = 0,
        reg_c_all_busy: bool = False,
        behind_all_busy: bool = False,
        reg_a_full: bool = False,
    ) -> None:
        """Initialize vanilla OAM region cursors, hidden slots, dirty hi-table, and $0AA0 sentinel."""
        # Reset region bases matching vanilla $0683C7 OAM_ResetRegionBases
        self.set_word(0x0FE0, 0x0170 if reg_a_full else (0x00B0 if d8_boss else 0x0030))
        self.set_word(0x0FE2, 0x0200 if d8_boss else 0x01D0)
        self.set_word(0x0FE4, min(0x0030, reg_c_used_slots * 4))
        self.set_word(0x0FE6, 0x0030)
        self.set_word(0x0FE8, 0x0030)
        self.set_word(0x0352, 0x0190)  # Standard LinkOAM base ($0990..$09BF)

        # Hide all 128 slots and pre-dirty unpacked hi-table ($0A20..$0A9F) with $FF
        for slot in range(128):
            off = slot * 4
            self.put(0x0800 + off + 0, 0x00)
            self.put(0x0800 + off + 1, 0xF0)
            self.put(0x0800 + off + 2, 0x00)
            self.put(0x0800 + off + 3, 0x00)
            self.put(0x0A20 + slot, 0xFF)

        # Mark already-used Region C slots as live non-$F0 (so free-slot scan skips them)
        busy_c = 12 if reg_c_all_busy else reg_c_used_slots
        for slot in range(busy_c):
            off = slot * 4
            self.put(0x0800 + off + 0, 0x40 + slot)
            self.put(0x0800 + off + 1, 0x40)
            self.put(0x0800 + off + 2, 0x55)
            self.put(0x0800 + off + 3, 0x30)
            self.put(0x0A20 + slot, 0x00)

        # Seed Boss Region A slots #12..#43 ($0830..$08AF, 32 slots = D8 Mantas budget)
        for slot in range(12, 44):
            off = slot * 4
            self.put(0x0800 + off + 0, 0x20 + slot)
            self.put(0x0800 + off + 1, BOSS_Y_SENTINEL)
            self.put(0x0800 + off + 2, BOSS_TILE_SENTINEL)
            self.put(0x0800 + off + 3, 0x24)
            self.put(0x0A20 + slot, 0x02)

        # Seed D8 Room $96 Region B carrier slots #116..#123 ($09D0..$09EF, 8 live carrier tiles)
        # Slots #124..#127 ($09F0..$09FF) remain hidden ($F0) unless behind_all_busy.
        # Slots #112..#115 ($09C0..$09CF) are Region F's tail (vanilla Region B is $01D0-$01FF):
        # hidden here, but items must never claim them (see assert_oam_guards_intact).
        if d8_boss:
            for slot in range(116, 124):
                off = slot * 4
                self.put(0x0800 + off + 0, 0x70 + (slot - 116) * 4)
                self.put(0x0800 + off + 1, CARRIER_Y_SENTINEL)
                self.put(0x0800 + off + 2, CARRIER_TILE_SENTINEL)
                self.put(0x0800 + off + 3, 0x2E)
                self.put(0x0A20 + slot, 0x02)
        if behind_all_busy:
            for slot in range(112, 128):
                off = slot * 4
                self.put(0x0800 + off + 0, 0x70)
                self.put(0x0800 + off + 1, CARRIER_Y_SENTINEL)
                self.put(0x0800 + off + 2, CARRIER_TILE_SENTINEL)
                self.put(0x0800 + off + 3, 0x2E)
                self.put(0x0A20 + slot, 0x02)

        # Seed $0AA0..$0AA5 (including $0AA1 BGSET1!) with sentinel pattern
        for i, b in enumerate(SENTINEL_0AA0):
            self.put(0x0AA0 + i, b)
        self.region_f_tail_before = [self.slot(idx) for idx in range(112, 116)]

    def setup_link(
        self,
        *,
        x: int = 0x0180,
        y: int = 0x0170,
        cam_x: int = 0x0100,
        cam_y: int = 0x0100,
        facing: int = 0x02,
        prio65: int = 0x20,
        floor_ee: int = 0x00,
        module: int = 0x07,
        indoors: int = 0x01,
        mask: int = 0x00,
    ) -> None:
        self.put(0x10, module)
        self.put(0x11, 0x00)
        self.put(0x1A, 0x04)
        self.put(0x1B, indoors)
        self.set_word(0x22, x)
        self.set_word(0x20, y)
        self.set_word(0xE2, cam_x)
        self.set_word(0xE8, cam_y)
        self.put(0x24, 0x00)
        self.put(0x25, 0x00)
        self.put(0x2F, facing)
        self.put(0x4B, 0x00)
        self.put(0x55, 0x00)
        self.put(0x5D, 0x00)
        self.put(0x65, prio65)
        self.put(0xBC, 0x10)  # MC Link sprite bank
        self.put(0xEE, floor_ee)
        self.put(0x02B2, mask)
        self.put(0x02E0, 0x00)
        self.put(0x0347, 0x0E)
        # Mark Col21 magic initialized ($3231 = "21") so active Col21 items render & idle ones fast-exit
        magic_addr = self.labels.get("Oracle_Col21_Magic", 0x7F5FC2)
        self.put(magic_addr, 0x31)
        self.put(magic_addr + 1, 0x32)

    def slot(self, idx: int) -> tuple[int, int, int, int, int]:
        off = idx * 4
        return (
            self.get(0x0800 + off + 0),
            self.get(0x0800 + off + 1),
            self.get(0x0800 + off + 2),
            self.get(0x0800 + off + 3),
            self.get(0x0A20 + idx),
        )

    def written_slots(self, start: int = 0, end: int = 128) -> list[tuple[int, int, int, int, int, int]]:
        """Return (idx, x, y, tile, attr, hi) for every slot whose hi-table is no longer pre-dirty $FF."""
        out = []
        for idx in range(start, end):
            x, y, t, attr, hi = self.slot(idx)
            if hi != 0xFF:
                out.append((idx, x, y, t, attr, hi))
        return out

    def assert_oam_guards_intact(
        self,
        tc: unittest.TestCase,
        *,
        check_boss_a: bool = True,
        check_d8_carrier: bool = False,
        check_reg_c_prefix: int = 0,
        written_range: tuple[int, int] | None = None,
    ) -> None:
        # 1. $0AA0..$0AA5 (including $0AA1 BGSET1) MUST NEVER be modified!
        actual_aa = bytes(self.get(0x0AA0 + i) for i in range(len(SENTINEL_0AA0)))
        tc.assertEqual(actual_aa, SENTINEL_0AA0, "OAM overflow corrupted $0AA0..$0AA5 (BGSET1)!")

        # 2. Boss Region A slots #12..#43 ($0830..$08AF) MUST NEVER be clobbered!
        if check_boss_a:
            for idx in range(12, 44):
                x, y, t, attr, hi = self.slot(idx)
                tc.assertEqual(
                    (y, t, hi),
                    (BOSS_Y_SENTINEL, BOSS_TILE_SENTINEL, 0x02),
                    f"Boss Region A slot #{idx} (${0x0800 + idx * 4:04X}) was clobbered!",
                )

        # 3. D8 Cloud Pad / Gale Manta Region B carrier slots #116..#123 ($09D0..$09EF) MUST NEVER be clobbered!
        if check_d8_carrier:
            for idx in range(116, 124):
                x, y, t, attr, hi = self.slot(idx)
                tc.assertEqual(
                    (y, t, hi),
                    (CARRIER_Y_SENTINEL, CARRIER_TILE_SENTINEL, 0x02),
                    f"D8 Region B carrier slot #{idx} (${0x0800 + idx * 4:04X}) was clobbered!",
                )
            # Region F tail #112..#115 ($09C0..$09CF) is not Region B: the behind-Link scan
            # starts at $01D0, so no item may write these slots.
            for idx, before in zip(range(112, 116), self.region_f_tail_before):
                tc.assertEqual(
                    self.slot(idx), before,
                    f"Region F slot #{idx} (${0x0800 + idx * 4:04X}) was claimed by a Region B scan!",
                )

        # 4. Pre-allocated Region C prefix slots MUST NEVER be clobbered!
        for idx in range(check_reg_c_prefix):
            x, y, t, attr, hi = self.slot(idx)
            tc.assertEqual(
                (y, t, hi),
                (0x40, 0x55, 0x00),
                f"Pre-existing Region C slot #{idx} was clobbered!",
            )

        # 5. Every touched OAM hi-table byte MUST have bits 2..7 == 0 (safe for $008602 unmasked ORA).
        lo_i, hi_i = written_range if written_range else (0, 128)
        for idx in range(lo_i, hi_i):
            hi = self.get(0x0A20 + idx)
            if hi != 0xFF:
                tc.assertEqual(
                    hi & 0xFC,
                    0x00,
                    f"OAM slot #{idx} hi-table ${0x0A20 + idx:04X} has dirty upper bits: {hi:#04x}",
                )


class TestItemsOamStaticAudit(unittest.TestCase):
    """Static invariants across all audited custom item and mask OAM drawers."""

    def test_no_unconditional_boss_region_a_allocs_in_custom_items_and_masks(self) -> None:
        forbidden_files = [
            "Items/rocs_cape.asm",
            "Items/gust_jar.asm",
            "Items/portal_rod.asm",
            "Items/deku_stick.asm",
            "Items/jump_feather.asm",
            "Items/tap_roll.asm",
            "Masks/garo_mask.asm",
            "Masks/extra_masks.asm",
            "Masks/form_abilities.asm",
            "Masks/goron_mask.asm",
        ]
        pat = re.compile(r"\bJSL\s+(?:\$0DBA80|OAM_AllocateFromRegionA)\b", re.IGNORECASE)
        for rel in forbidden_files:
            code = _strip_asm_comments((ROOT / rel).read_text(encoding="utf-8"))
            self.assertIsNone(
                pat.search(code),
                f"{rel} must not call Boss Region A ($0DBA80) directly!",
            )

        # Items/col21_items.asm may only call $0DBA80 inside Col21_PillarOpenBatch2 after guarding $0170 - $0FE0.
        col21_code = _strip_asm_comments((ROOT / "Items/col21_items.asm").read_text(encoding="utf-8"))
        matches = list(pat.finditer(col21_code))
        self.assertEqual(len(matches), 1, "col21_items.asm should have exactly 1 guarded Region A tail fallback")
        b2_idx = col21_code.index("Col21_PillarOpenBatch2:")
        b2_end = col21_code.index("Col21_PillarEnsureSlot:")
        self.assertGreater(matches[0].start(), b2_idx)
        self.assertLess(matches[0].start(), b2_end)
        self.assertIn("LDA.w #$0170 : SEC : SBC.w $0FE0", col21_code[b2_idx:b2_end])

    def test_deku_stick_has_zero_hardcoded_oam_slot_writes(self) -> None:
        code = _strip_asm_comments((ROOT / "Items/deku_stick.asm").read_text(encoding="utf-8"))
        for bad in ("$0810", "$0811", "$0814", "$0815", "$0A24", "$0A25"):
            self.assertNotIn(bad, code, f"Items/deku_stick.asm still contains hardcoded OAM address {bad}")
        self.assertIn("OAM_AllocateFromRegionC", code)
        self.assertIn("DekuStick_RenderOam:", code)

    def test_region_b_and_c_headroom_guards_present_in_all_audited_drawers(self) -> None:
        expected_guards = {
            "Items/rocs_cape.asm": ("$0FE4", "$0FE2"),
            "Items/gust_jar.asm": ("$0FE4", "$0FE2"),
            "Items/portal_rod.asm": ("$0FE4", "$0FE2"),
            "Items/deku_stick.asm": ("$0FE4",),
            "Items/col21_items.asm": ("$0FE4", "$0FE0"),
            "Masks/garo_mask.asm": ("$0FE2",),
            "Masks/extra_masks.asm": ("$0FE4", "$0FE2"),
            "Masks/form_abilities.asm": ("$0FE4", "$0FE2"),
        }
        for rel, addrs in expected_guards.items():
            code = _strip_asm_comments((ROOT / rel).read_text(encoding="utf-8"))
            for addr in addrs:
                self.assertIn(addr, code, f"{rel} missing OAM headroom check on {addr}")


class TestItemsOamRuntimeAudit(unittest.TestCase):
    """Real-ROM 65816 LakeSNES OAM runtime verification against vanilla $0DBA80/$0DBA84/$0DBA88."""

    @classmethod
    def setUpClass(cls) -> None:
        lib_path = find_lakesnes()
        if lib_path is None:
            raise unittest.SkipTest("LakeSNES shared library not available")
        cls.lib = load_lakesnes_lib(lib_path)
        rom_path, sym_path = _resolve_rom_and_sym()
        cls.rom = rom_path.read_bytes()
        cls.syms = _parse_sym(sym_path)

    def sym(self, name: str) -> int:
        for candidate in (f"Oracle_{name}", name):
            if candidate in self.syms:
                return self.syms[candidate]
        self.fail(f"Symbol {name!r} missing from ROM .sym")

    def make_fx(self) -> OamAuditFixture:
        return OamAuditFixture(self.lib, self.rom, self.syms)

    # ------------------------------------------------------------------
    # 1. Roc's Cape
    # ------------------------------------------------------------------
    def test_rocs_cape_region_c_and_d8_boss_behind_link_safety(self) -> None:
        # A. Up/Left/Right glide uses bounded Region C ($0800..$082F), never Boss Region A ($0830..$08AF)
        for facing, frame in ((0x00, 12), (0x04, 2), (0x06, 2)):
            fx = self.make_fx()
            try:
                fx.init_oam_frame(d8_boss=True, reg_c_used_slots=2)
                fx.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, facing=facing, prio65=0x30, floor_ee=1)
                fx.put(0x5D, 0x02); fx.put(0x4D, 0x02)
                fx.put(self.sym("RocsCape_State"), 0x02)
                fx.put(self.sym("RocsCape_Timer"), 30)
                fx.put(self.sym("RocsCape_Dir"), facing)
                fx.put(self.sym("RocsCape_Frame"), frame)
                fx.put(0x7FF3BB, 0x40)  # !FlipRoll_UploadedTag ready for MC Link ($40)

                res = fx.run_jsl(
                    self.sym("FeatherFlip_DrawPoseHook"),
                    db=0x0D,
                    stop_addrs=(0x0DAA18,),
                )
                self.assertEqual(res, 0x0DAA18)
                fx.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True, check_reg_c_prefix=2)

                mantle = [s for s in fx.written_slots(2, 12) if s[3] == 0x07 and s[2] != 0xF0]
                self.assertGreaterEqual(len(mantle), 1, f"D8 camera mismatch facing={facing}: mantle must be visible")
                for _, _, _, _, attr, hi in mantle:
                    self.assertEqual(attr & 0x30, 0x30, "Mantle must inherit Link $65=$30 priority")
                    self.assertEqual(hi & 0xFC, 0x00)
            finally:
                fx.close()

        # B. Down glide in D8 Room $96 ($0FE2=$0200, carrier in $09D0..$09EF): lands in free $09F0..$09FF, zero clobber!
        fx_d = self.make_fx()
        try:
            fx_d.init_oam_frame(d8_boss=True)
            fx_d.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, facing=0x02, prio65=0x30, floor_ee=1)
            fx_d.put(0x5D, 0x02); fx_d.put(0x4D, 0x02)
            fx_d.put(self.sym("RocsCape_State"), 0x02)
            fx_d.put(self.sym("RocsCape_Timer"), 30)
            fx_d.put(self.sym("RocsCape_Dir"), 0x02)
            fx_d.put(self.sym("RocsCape_Frame"), 7)
            fx_d.put(0x7FF3BB, 0x40)

            res = fx_d.run_jsl(self.sym("FeatherFlip_DrawPoseHook"), db=0x0D, stop_addrs=(0x0DAA18,))
            self.assertEqual(res, 0x0DAA18)
            fx_d.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
            behind = [s for s in fx_d.written_slots(124, 128) if s[3] == 0x07 and s[2] != 0xF0]
            self.assertEqual(len(behind), 2, "Down mantle in D8 must use behind-Link free slots #124..#125")
        finally:
            fx_d.close()

        # C. Down glide when ALL behind-Link slots #112..#127 are busy: skips cleanly with zero clobber or $0AA0 write!
        fx_full = self.make_fx()
        try:
            fx_full.init_oam_frame(d8_boss=True, behind_all_busy=True)
            fx_full.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, facing=0x02, prio65=0x30)
            fx_full.put(0x5D, 0x02); fx_full.put(0x4D, 0x02)
            fx_full.put(self.sym("RocsCape_State"), 0x02)
            fx_full.put(self.sym("RocsCape_Timer"), 30)
            fx_full.put(self.sym("RocsCape_Dir"), 0x02)
            fx_full.put(self.sym("RocsCape_Frame"), 7)
            fx_full.put(0x7FF3BB, 0x40)
            res = fx_full.run_jsl(self.sym("FeatherFlip_DrawPoseHook"), db=0x0D, stop_addrs=(0x0DAA18,))
            self.assertEqual(res, 0x0DAA18)
            fx_full.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
        finally:
            fx_full.close()

    def test_behind_scan_claim_advances_region_b_offset(self) -> None:
        # I1: Region B nearly full ($0FE2=$01FC, 1 slot left) and slots #116..#125 live.
        # The 2-slot Down mantle must scan into the free #126..#127 ($01F8..$01FF) and
        # advance $0FE2 past them, so a later vanilla Region B alloc cannot reuse them.
        fx = self.make_fx()
        try:
            fx.init_oam_frame()
            for slot in range(116, 126):
                off = slot * 4
                fx.put(0x0800 + off + 0, 0x70)
                fx.put(0x0800 + off + 1, CARRIER_Y_SENTINEL)
                fx.put(0x0800 + off + 2, CARRIER_TILE_SENTINEL)
                fx.put(0x0800 + off + 3, 0x2E)
                fx.put(0x0A20 + slot, 0x02)
            fx.set_word(0x0FE2, 0x01FC)
            fx.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, facing=0x02, prio65=0x30, floor_ee=1)
            fx.put(0x5D, 0x02); fx.put(0x4D, 0x02)
            fx.put(self.sym("RocsCape_State"), 0x02)
            fx.put(self.sym("RocsCape_Timer"), 30)
            fx.put(self.sym("RocsCape_Dir"), 0x02)
            fx.put(self.sym("RocsCape_Frame"), 7)
            fx.put(0x7FF3BB, 0x40)
            res = fx.run_jsl(self.sym("FeatherFlip_DrawPoseHook"), db=0x0D, stop_addrs=(0x0DAA18,))
            self.assertEqual(res, 0x0DAA18)
            fx.assert_oam_guards_intact(self, check_boss_a=True)
            for idx in range(112, 116):
                self.assertEqual(fx.get(0x0A20 + idx), 0xFF, f"Region F slot #{idx} must stay untouched")
            mantle = [s for s in fx.written_slots(126, 128) if s[3] == 0x07 and s[2] != 0xF0]
            self.assertEqual(len(mantle), 2, "Down mantle must claim the free #126..#127")
            self.assertEqual(fx.get_word(0x0FE2), 0x0200, "$0FE2 must advance past the claimed run")
        finally:
            fx.close()

    # ------------------------------------------------------------------
    # 2. Gust Jar
    # ------------------------------------------------------------------
    def test_gust_jar_region_c_d8_safety_priority_and_camera_mismatch(self) -> None:
        # A. Tier 3 Inhale (facing Right) in D8 Room $96 with camera hi-byte mismatch + $65=$30 vs $EE=1
        fx = self.make_fx()
        try:
            fx.init_oam_frame(d8_boss=True, reg_c_used_slots=1)
            fx.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, facing=0x06, prio65=0x30, floor_ee=1)
            fx.put(0x0273, 0x01)  # State 1 Inhale
            fx.put(0x0274, 0x01)  # Button Y
            fx.put(0x0275, 0x40)  # Charge Tier 3
            fx.put(0x0276, 0x03)  # Tier 3
            fx.put(0x0277, 0x06)  # !GustJarDir = Right
            fx.put(0x027F, 0x04)  # Owns pose

            res = fx.run_jsl(self.sym("GustJar_LinkPoseOamHook"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True, check_reg_c_prefix=1)

            c_vis = [s for s in fx.written_slots(1, 12) if s[2] != 0xF0]
            self.assertGreaterEqual(len(c_vis), 7, "Held jar + Tier 3 inhale funnel must render in Region C in D8")
            for _, _, _, _, attr, hi in c_vis:
                self.assertEqual(attr & 0x30, 0x30, "Gust Jar must use $65=$30 (never $10 OAM hole)")
                self.assertEqual(hi & 0xFC, 0x00)
        finally:
            fx.close()

        # B. Held Jar Up in D8 Room $96 ($0FE2=$0200) + crowded Region C ($0FE4=$0028, only 2 slots free)
        fx_u = self.make_fx()
        try:
            fx_u.init_oam_frame(d8_boss=True, reg_c_used_slots=10)
            fx_u.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, facing=0x00, prio65=0x30, floor_ee=1)
            fx_u.put(0x0273, 0x01)
            fx_u.put(0x0274, 0x01)
            fx_u.put(0x0275, 0x40)
            fx_u.put(0x0276, 0x03)
            fx_u.put(0x0277, 0x00)  # !GustJarDir = Up -> Held Jar in behind-Link slots
            fx_u.put(0x027F, 0x04)

            res = fx_u.run_jsl(self.sym("GustJar_LinkPoseOamHook"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx_u.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True, check_reg_c_prefix=10)
            # Behind-Link held jar uses #124..#125 without touching carrier #116..#123
            jar_behind = [s for s in fx_u.written_slots(124, 128) if s[3] == 0x07 and s[2] != 0xF0]
            self.assertEqual(len(jar_behind), 1, "Held Jar Up in D8 must use behind-Link free slots")
        finally:
            fx_u.close()

        # C. Blast Wave Tier 3 in D8 Room $96 with camera hi-byte mismatch + crowded Region C (only 2 slots free)
        fx_w = self.make_fx()
        try:
            fx_w.init_oam_frame(d8_boss=True, reg_c_used_slots=10)
            fx_w.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, facing=0x06, prio65=0x30, floor_ee=1)
            fx_w.put(0x0273, 0x02)  # State 2 Blast Wave
            fx_w.put(0x0274, 0x01)
            fx_w.put(0x0276, 0x03)  # Tier 3 (wants 5 slots, clamped to 2!)
            fx_w.put(0x0277, 0x06)  # !GustJarDir = Right
            fx_w.put(0x027A, 0x10)  # !GustJarWaveTmr
            fx_w.set_word(0x027B, 0x0DA8)  # !GustJarWaveXL/H
            fx_w.set_word(0x027D, 0x1376)  # !GustJarWaveYL/H
            fx_w.put(0x027F, 0x00)  # Follow-through ended

            res = fx_w.run_jsl(self.sym("GustJar_LinkPoseOamHook"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx_w.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True, check_reg_c_prefix=10)
            wave_vis = [s for s in fx_w.written_slots(10, 12) if s[2] != 0xF0]
            self.assertEqual(len(wave_vis), 2, "Blast Wave must clamp cleanly to 2 free Region C slots")
            self.assertEqual(wave_vis[0][3], 0x09)
            self.assertEqual(wave_vis[0][4] & 0x30, 0x30)
        finally:
            fx_w.close()

    # ------------------------------------------------------------------
    # 3. Portal Rod
    # ------------------------------------------------------------------
    def test_portal_rod_region_c_reticle_d8_camera_prio_and_warp_burst(self) -> None:
        fx = self.make_fx()
        try:
            fx.init_oam_frame(d8_boss=True, reg_c_used_slots=1)
            fx.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, facing=0x00, prio65=0x30, floor_ee=1)
            fx.put(self.sym("Portal_VramLastRoom"), 0x01)  # matches $1B=1 ^ $8A=0 ^ $A0=0 ^ $A1=0 ^ SavedWorld=0
            fx.put(self.sym("Portal_AimState"), 0x01)
            fx.put(self.sym("Portal_AimHoldFrames"), 16)
            fx.put(self.sym("Portal_AimDir"), 0x00)  # Facing Up -> hilt behind Link
            fx.set_word(self.sym("Portal_AimXLo"), 0x0D80)
            fx.set_word(self.sym("Portal_AimYLo"), 0x1340)
            fx.put(self.sym("Portal_AimValid"), 0x01)
            fx.put(self.sym("Portal_AimColor"), 0x01)

            res = fx.run_jsl(self.sym("PortalRod_LinkPoseOamHook"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True, check_reg_c_prefix=1)

            # Hilt behind Link at #124, Spark + Reticle in Region C #1..#2 (NEVER Boss Region A!)
            hilt = [s for s in fx.written_slots(124, 128) if s[3] == 0x07 and s[2] != 0xF0]
            self.assertEqual(len(hilt), 1, "Portal Rod Up hilt must render in behind-Link free slot in D8")
            self.assertEqual(hilt[0][4] & 0x30, 0x30, "Hilt must inherit $65=$30 priority")

            c_sprs = [s for s in fx.written_slots(1, 12) if s[2] != 0xF0]
            self.assertEqual(len(c_sprs), 2, "Cue spark + Hold reticle must render in Region C in D8")
            self.assertEqual(c_sprs[1][3], 0x09, "Hold reticle must use tile $09 in Region C")
            self.assertEqual(c_sprs[1][4] & 0x30, 0x30, "Reticle must inherit $65=$30 priority (no OAM hole)")
        finally:
            fx.close()

        # Warp burst with Region C completely full skips cleanly without clobbering Boss Region A & decrements timer
        fx_b = self.make_fx()
        try:
            fx_b.init_oam_frame(d8_boss=True, reg_c_used_slots=12, reg_c_all_busy=True)
            fx_b.setup_link(x=0x0180, y=0x0170, cam_x=0x0100, cam_y=0x0100)
            fx_b.put(self.sym("Portal_WarpFxTimer"), 0x10)
            fx_b.put(self.sym("Portal_WarpFxDstSlot"), 0x02)
            fx_b.put(self.sym("Portal_WarpFxColor"), 0x24)
            fx_b.put(0x0D80 + 2, 0x01)  # SprAction[2] = open portal
            fx_b.set_word(0x00, 0x0060); fx_b.set_word(0x02, 0x0060)

            res = fx_b.run_jsl(self.sym("Portal_DrawWarpBurst_Long"), x=2, db=0x31)
            self.assertEqual(res, "RETURN")
            fx_b.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True, check_reg_c_prefix=12)
            self.assertEqual(fx_b.get(self.sym("Portal_WarpFxTimer")), 0x0F, "Timer still ticks when Region C is full")
        finally:
            fx_b.close()

    # ------------------------------------------------------------------
    # 4. Deku Stick
    # ------------------------------------------------------------------
    def test_deku_stick_dynamic_region_c_priority_d8_and_edge_clip(self) -> None:
        # A. Lit stick allocates dynamically AFTER existing Region C slots (never touches hardcoded $0810/$0814!)
        fx = self.make_fx()
        try:
            fx.init_oam_frame(d8_boss=True, reg_c_used_slots=6)  # slots #0..#5 (including #4/$0810, #5/$0814) occupied!
            fx.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, facing=0x06, prio65=0x30, floor_ee=1)
            fx.put(self.sym("DekuStick_State"), 0x02)  # Lit!

            res = fx.run_jsl(self.sym("DekuStick_RenderOam"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True, check_reg_c_prefix=6)

            stick_sprs = [s for s in fx.written_slots(6, 12) if s[2] != 0xF0]
            self.assertEqual(len(stick_sprs), 2, "Lit Deku Stick must allocate 2 dynamic Region C slots (#6..#7)")
            self.assertEqual(stick_sprs[1][3], 0x9C, "Slot 1 is flame tile $9C")
            for _, _, _, _, attr, hi in stick_sprs:
                self.assertEqual(attr & 0x30, 0x30, "Deku Stick must inherit Link $65=$30 priority")
                self.assertEqual(hi & 0xFC, 0x00)
        finally:
            fx.close()

        # B. Top-left edge clip (Link near X=2, Y=2 facing Up -> negative flame Y): must clip cleanly, zero wrap!
        fx_e = self.make_fx()
        try:
            fx_e.init_oam_frame()
            fx_e.setup_link(x=0x0102, y=0x0102, cam_x=0x0100, cam_y=0x0100, facing=0x00, prio65=0x20)
            fx_e.put(self.sym("DekuStick_State"), 0x02)

            res = fx_e.run_jsl(self.sym("DekuStick_RenderOam"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx_e.assert_oam_guards_intact(self, check_boss_a=True)
            sprs = fx_e.written_slots(0, 12)
            self.assertEqual(len(sprs), 2)
            for idx, x, y, _, _, hi in sprs:
                if y != 0xF0:
                    # Either normal onscreen [0..223] or smooth top-edge [-7..-1] = $F9..$FF (never $D0..$EF wrap!)
                    self.assertTrue(y < 0xE0 or y >= 0xF9, f"Deku Stick slot {idx} wrapped Y={y:#04x}")
                self.assertEqual(hi & 0xFC, 0x00)
        finally:
            fx_e.close()

    # ------------------------------------------------------------------
    # 5. Col21 Items (Clockwork Beetle, Lens of Truth, Tempest Harp)
    # ------------------------------------------------------------------
    def test_col21_beetle_lens_and_tempest_oam_bounds_and_edge_clips(self) -> None:
        # A. Clockwork Beetle: left/right/top edge clip (zero pip/trail wrap!) + Region C clamp + $65=$30 priority
        for bx, by in ((0x0102, 0x0104), (0x01F5, 0x0160)):
            fx = self.make_fx()
            try:
                fx.init_oam_frame(d8_boss=True, reg_c_used_slots=9)  # only 3 Region C slots free!
                fx.setup_link(x=0x0180, y=0x0170, cam_x=0x0100, cam_y=0x0100, prio65=0x30, floor_ee=1)
                fx.put(self.sym("Beetle_Active"), 0x01)
                fx.set_word(self.sym("Beetle_XLo"), bx)
                fx.set_word(self.sym("Beetle_YLo"), by)
                fx.put(self.sym("Beetle_Dir"), 0x04)
                fx.put(self.sym("Beetle_Timer"), 200)
                fx.put(self.sym("Beetle_Flags"), 0x01)  # A-boost active

                res = fx.run_jsl(self.sym("Col21Items_RenderOam"), db=0x0D)
                self.assertEqual(res, "RETURN")
                fx.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True, check_reg_c_prefix=9)
                self.assertEqual(fx.get_word(0x0FE4), 0x0030, "Beetle must clamp to 3 remaining Region C slots")
                b_sprs = fx.written_slots(9, 12)
                self.assertEqual(len(b_sprs), 3)
                self.assertEqual(b_sprs[0][3], 0x09)
                self.assertEqual(b_sprs[0][4] & 0x30, 0x30, "Beetle must inherit $65=$30 priority")
            finally:
                fx.close()

        # Verify zero 8-bit wraparound for all 4 pips + boost trail at left (sx=2, sy=4) and right (sx=245) edges
        fx_be = self.make_fx()
        try:
            fx_be.init_oam_frame()
            fx_be.setup_link(x=0x0180, y=0x0170, cam_x=0x0100, cam_y=0x0100, prio65=0x20)
            fx_be.put(self.sym("Beetle_Active"), 0x01)
            fx_be.set_word(self.sym("Beetle_XLo"), 0x0102)  # sx = 2 (pip0 dx=-4 -> -2, must clip!)
            fx_be.set_word(self.sym("Beetle_YLo"), 0x0140)  # sy = 64
            fx_be.put(self.sym("Beetle_Dir"), 0x06)         # Right -> boost trail dx=-8 -> -6, must clip!
            fx_be.put(self.sym("Beetle_Timer"), 200)
            fx_be.put(self.sym("Beetle_Flags"), 0x01)

            res = fx_be.run_jsl(self.sym("Col21Items_RenderOam"), db=0x0D)
            self.assertEqual(res, "RETURN")
            for idx, x, y, tile, _, hi in fx_be.written_slots(2, 7):
                if y != 0xF0:
                    self.assertLess(x, 0x40, f"Beetle pip/trail slot {idx} wrapped across left edge to X={x:#04x}!")
                self.assertEqual(hi & 0xFC, 0x00)
        finally:
            fx_be.close()

        # B. Lens of Truth: crowded Region C degrades to 1-slot glint + Slot 0 X=0 bob never wraps to $FE!
        fx_l = self.make_fx()
        try:
            fx_l.init_oam_frame(d8_boss=True, reg_c_used_slots=10)  # only 2 slots free (< 6)
            fx_l.setup_link(x=0x00FC, y=0x0160, cam_x=0x0100, cam_y=0x0100, prio65=0x30, floor_ee=1)
            fx_l.put(0x1A, 0x0C)  # BobTbl[(0x0C>>1)&7 = 6] = $FE (-2) -> LinkX+4-2 = $00FE (-2 off left!)
            fx_l.put(self.sym("Lens_Active"), 0x01)

            res = fx_l.run_jsl(self.sym("Col21Items_RenderOam"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx_l.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True, check_reg_c_prefix=10)
            self.assertEqual(fx_l.get_word(0x0FE4), 0x002C, "Crowded Lens must allocate 1-slot degraded glint")
            glint = fx_l.slot(10)
            self.assertEqual(glint[1], 0xF0, "Offscreen-left bobbed Lens glint must hide at $F0 (no wrap to $FE!)")
        finally:
            fx_l.close()

        # C. Tempest Harp Act 3 Pillars (15 sprites) with D8 Boss active ($0FE0=$00B0, Boss in $0830..$08AF):
        #    Batch 1 fills Region C ($0800..$082F), Batch 2 safely uses free Region A tail ($08B0..$08BB)!
        fx_t = self.make_fx()
        try:
            fx_t.init_oam_frame(d8_boss=True, reg_c_used_slots=0)
            fx_t.setup_link(x=0x0180, y=0x0170, cam_x=0x0100, cam_y=0x0100, prio65=0x30)
            fx_t.put(self.sym("Tempest_State"), 0x03)
            fx_t.put(self.sym("Tempest_Timer"), 48)  # elapsed=12 -> all 3 bolts x (1 starburst + 4 segs) = 15 sprites!
            fx_t.put(self.sym("Tempest_BoltCount"), 0x03)
            for b_i, (bx, by) in enumerate(((0x0140, 0x0180), (0x0180, 0x0190), (0x01B0, 0x0180))):
                fx_t.set_word(self.sym("Tempest_Bolt0XLo") + b_i * 4, bx)
                fx_t.set_word(self.sym("Tempest_Bolt0YLo") + b_i * 4, by)

            res = fx_t.run_jsl(self.sym("Col21Items_RenderOam"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx_t.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
            self.assertEqual(fx_t.get_word(0x0FE4), 0x0030, "Batch 1 must stop cleanly at Region C boundary $0030")
            self.assertEqual(fx_t.get_word(0x0FE0), 0x00BC, "Batch 2 must allocate 3 slots cleanly at $00B0..$00BB")
            c_cnt = len([s for s in fx_t.written_slots(0, 12) if s[2] != 0xF0])
            a_tail_cnt = len([s for s in fx_t.written_slots(44, 47) if s[2] != 0xF0])
            self.assertEqual(c_cnt + a_tail_cnt, 15, "All 15 Tempest Pillar sprites rendered across 2 safe batches")
        finally:
            fx_t.close()

        # D. Tempest Harp Act 3 Pillars when BOTH Region C ($0030) and Region A ($0170) are full: zero writes!
        fx_tf = self.make_fx()
        try:
            fx_tf.init_oam_frame(d8_boss=True, reg_c_used_slots=12, reg_c_all_busy=True, reg_a_full=True)
            fx_tf.setup_link(x=0x0180, y=0x0170, cam_x=0x0100, cam_y=0x0100)
            fx_tf.put(self.sym("Tempest_State"), 0x03)
            fx_tf.put(self.sym("Tempest_Timer"), 48)
            fx_tf.put(self.sym("Tempest_BoltCount"), 0x03)
            fx_tf.set_word(self.sym("Tempest_Bolt0XLo"), 0x0180)
            fx_tf.set_word(self.sym("Tempest_Bolt0YLo"), 0x0180)
            res = fx_tf.run_jsl(self.sym("Col21Items_RenderOam"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx_tf.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True, check_reg_c_prefix=12)
        finally:
            fx_tf.close()

    # ------------------------------------------------------------------
    # 6. Jump Feather & Tap-Roll (D8 camera + offscreen -20 clip)
    # ------------------------------------------------------------------
    def test_jump_feather_and_tap_roll_d8_camera_and_offscreen_clip(self) -> None:
        # Tap-Roll visible in D8 camera mismatch ($22=$0D80, $E2=$0C00)
        fx = self.make_fx()
        try:
            fx.init_oam_frame(d8_boss=True)
            fx.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, facing=0x06, prio65=0x30)
            fx.set_word(self.sym("TapRoll_Marker"), 0x524C)
            fx.put(self.sym("TapRoll_Active"), 0x01)
            fx.put(self.sym("TapRoll_State"), 0x02)  # Active roll
            fx.put(self.sym("TapRoll_Timer"), 0x0C)
            fx.put(self.sym("TapRoll_Dir"), 0x06)
            fx.put(0x7FF3BB, 0x80)  # !FlipRoll_UploadedTag ready for Roll ($80)

            res = fx.run_jsl(self.sym("FeatherFlip_DrawPoseHook"), db=0x0D, stop_addrs=(0x0DAA18,))
            self.assertEqual(res, 0x0DAA18)
            fx.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
            link_vis = [s for s in fx.written_slots(100, 112) if s[2] != 0xF0]
            self.assertEqual(len(link_vis), 2, "Tap-Roll must draw 2 visible Link tiles in D8 camera mismatch")
            for _, _, _, _, _, hi in link_vis:
                self.assertEqual(hi & 0xFC, 0x00)
        finally:
            fx.close()

        # Also verify Jump Feather flip in D8 camera mismatch AND offscreen left (-20) clip
        for lx, cx, expect_vis in ((0x0D80, 0x0C00, True), (0x00EC, 0x0100, False)):
            fx_f = self.make_fx()
            try:
                fx_f.init_oam_frame(d8_boss=True)
                fx_f.setup_link(x=lx, y=0x1370 if expect_vis else 0x0170, cam_x=cx, cam_y=0x1200 if expect_vis else 0x0100, facing=0x06, prio65=0x30)
                fx_f.put(0x5D, 0x02); fx_f.put(0x4D, 0x02)
                fx_f.set_word(self.sym("FeatherFlip_Marker"), 0x464C)  # 'FL'
                fx_f.put(self.sym("FeatherFlip_Active"), 0x01)
                fx_f.put(self.sym("FeatherFlip_Timer"), 0x0A)
                fx_f.put(self.sym("FeatherFlip_Frame"), 0x02)
                fx_f.put(self.sym("FeatherFlip_Dir"), 0x06)
                fx_f.put(0x7FF3BB, 0x02)  # !FlipRoll_UploadedTag ready for Flip

                res = fx_f.run_jsl(self.sym("FeatherFlip_DrawPoseHook"), db=0x0D, stop_addrs=(0x0DAA18,))
                self.assertEqual(res, 0x0DAA18)
                fx_f.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
                link_vis = [s for s in fx_f.written_slots(100, 112) if s[2] != 0xF0]
                if expect_vis:
                    self.assertEqual(len(link_vis), 2, "FeatherFlip must stay visible in D8 camera mismatch")
                else:
                    self.assertEqual(len(link_vis), 0, "FeatherFlip must clip offscreen Link (SX=-20) cleanly to $F0")
            finally:
                fx_f.close()

    # ------------------------------------------------------------------
    # 7. Masks (Garo Glide, Frog Tongue, Helix Tempest/Beam, Form Abilities, Goron)
    # ------------------------------------------------------------------
    def test_garo_glide_d8_full_region_b_no_0aa1_overflow(self) -> None:
        # Up/Down requests 4 slots ($10 B) — previously overflowed Region B backup $01F8 -> $0AA0..$0AA2!
        for facing in (0x00, 0x02, 0x04, 0x06):
            for all_busy in (False, True):
                fx = self.make_fx()
                try:
                    fx.init_oam_frame(d8_boss=True, behind_all_busy=all_busy)
                    fx.setup_link(
                        x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200,
                        facing=facing, prio65=0x30, floor_ee=1, mask=0x08,
                    )
                    fx.put(0x5D, 0x02); fx.put(0x4D, 0x02)
                    fx.put(self.sym("GaroMaskOwned"), 0x01)
                    fx.put(self.sym("GaroGlideTimer"), 0x10)
                    fx.put(self.sym("GaroGlideTick"), 0x04)

                    res = fx.run_jsl(self.sym("GaroGlide_LinkPoseOamHook"), db=0x0D)
                    self.assertEqual(res, "RETURN")
                    fx.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
                    if not all_busy:
                        wings = [s for s in fx.written_slots(124, 128) if s[2] != 0xF0]
                        self.assertGreaterEqual(len(wings), 3, f"Garo Glide facing={facing} must draw in #124..#127")
                        self.assertEqual(wings[0][4] & 0x30, 0x30, "Garo Glide must inherit $65=$30")
                finally:
                    fx.close()

    def test_frog_tongue_d8_full_region_b_and_upward_clip_no_phantom_wrap(self) -> None:
        # A. Facing Up (7 segments = $1C B!) in D8 Room $96 ($0FE2=$0200): clamps cleanly to #124..#127, ZERO $0AA0 write!
        fx = self.make_fx()
        try:
            fx.init_oam_frame(d8_boss=True)
            fx.setup_link(x=0x0180, y=0x0170, cam_x=0x0100, cam_y=0x0100, facing=0x00, prio65=0x30, mask=0x0C)
            fx.put(self.sym("FrogTongue_State"), 0x01)
            fx.put(self.sym("FrogTongue_Length"), 56)  # 7 segments!
            fx.put(self.sym("FrogTongue_Dir"), 0x00)   # Facing Up

            res = fx.run_jsl(self.sym("ExtraMasks_RenderOam"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
            segs = [s for s in fx.written_slots(124, 128) if s[2] != 0xF0]
            self.assertEqual(len(segs), 4, "Frog Tongue Up in D8 clamps cleanly to 4 free behind-Link slots")
        finally:
            fx.close()

        # B. Facing Up near top edge (LinkY=$010E, CamY=$0100 -> mouth sy=6, 7 segments): ZERO phantom $E8/$E0/$D8 wrap!
        fx_top = self.make_fx()
        try:
            fx_top.init_oam_frame()
            fx_top.setup_link(x=0x0180, y=0x010E, cam_x=0x0100, cam_y=0x0100, facing=0x00, prio65=0x20, mask=0x0C)
            fx_top.put(self.sym("FrogTongue_State"), 0x01)
            fx_top.put(self.sym("FrogTongue_Length"), 56)  # 7 segments upward from sy=6
            fx_top.put(self.sym("FrogTongue_Dir"), 0x00)

            res = fx_top.run_jsl(self.sym("ExtraMasks_RenderOam"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx_top.assert_oam_guards_intact(self, check_boss_a=True)
            emitted = fx_top.written_slots(116, 128)
            self.assertEqual(len(emitted), 7)
            for idx, x, y, tile, attr, hi in emitted:
                if y != 0xF0:
                    self.assertLess(y, 0x20, f"Frog Tongue upward clip wrapped to bottom screen Y={y:#04x}!")
                self.assertEqual(hi & 0xFC, 0x00)
        finally:
            fx_top.close()

    def test_helix_tempest_phase1_phase2_clamped_region_c_and_priority(self) -> None:
        # Phase 2 requests 10 slots ($28 B): with 6 Region C slots already used ($0FE4=$0018),
        # MUST clamp strictly to 6 remaining slots and NEVER overflow into Boss Region A ($0830)!
        for timer, wave_mask, diag_mask in ((40, 0x00, 0x00), (18, 0x0F, 0x0F)):
            fx = self.make_fx()
            try:
                fx.init_oam_frame(d8_boss=True, reg_c_used_slots=6)
                fx.setup_link(x=0x0180, y=0x0170, cam_x=0x0100, cam_y=0x0100, prio65=0x30, floor_ee=1, mask=0x0D)
                fx.put(self.sym("HelixTempest_Timer"), timer)
                fx.put(self.sym("HelixTempest_WaveMask"), wave_mask)
                fx.put(self.sym("HelixTempest_DiagMask"), diag_mask)
                fx.set_word(self.sym("HelixTempest_XLo"), 0x0188)
                fx.set_word(self.sym("HelixTempest_YLo"), 0x0178)
                fx.put(self.sym("HelixTempest_Dist"), 16)
                fx.put(self.sym("HelixTempest_DiagDist"), 16)

                res = fx.run_jsl(self.sym("ExtraMasks_RenderOam"), db=0x0D)
                self.assertEqual(res, "RETURN")
                fx.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True, check_reg_c_prefix=6)
                self.assertEqual(fx.get_word(0x0FE4), 0x0030)
                drawn = [s for s in fx.written_slots(6, 12) if s[2] != 0xF0]
                self.assertGreaterEqual(len(drawn), 1)
                for _, _, _, _, attr, hi in drawn:
                    self.assertEqual(attr & 0x30, 0x30, "Helix Tempest must inherit $65=$30 (no OAM hole)")
                    self.assertEqual(hi & 0xFC, 0x00)
            finally:
                fx.close()

    def test_form_abilities_d8_full_region_b_c_and_goron_camera_mismatch(self) -> None:
        # A. Bunny Hop (Region B) & Zora Barrier (Region C) with D8 full buffers: zero carrier/boss/0AA0 clobber!
        fx_b = self.make_fx()
        try:
            fx_b.init_oam_frame(d8_boss=True)
            fx_b.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, prio65=0x30, floor_ee=1, mask=0x04)
            fx_b.put(self.sym("FormAnim_Pose"), 0xFF)
            fx_b.put(self.sym("BunnyHop_Timer"), 14)

            res = fx_b.run_jsl(self.sym("FormAnim_PoseOamHook"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx_b.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
        finally:
            fx_b.close()

        # Zora Barrier in D8 camera mismatch + $65=$30 vs $EE=1 renders onscreen with priority $30
        fx_z = self.make_fx()
        try:
            fx_z.init_oam_frame(d8_boss=True)
            fx_z.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, prio65=0x30, floor_ee=1, mask=0x02)
            fx_z.put(self.sym("FormAnim_Pose"), 0xFF)
            fx_z.put(self.sym("ZoraBarrier_Timer"), 20)

            res = fx_z.run_jsl(self.sym("FormAnim_PoseOamHook"), db=0x0D)
            self.assertEqual(res, "RETURN")
            fx_z.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
            sparks = [s for s in fx_z.written_slots(0, 12) if s[2] != 0xF0]
            self.assertEqual(len(sparks), 4, "Zora Barrier must emit 4 sparks in D8 camera mismatch")
            for _, _, _, _, attr, hi in sparks:
                self.assertEqual(attr & 0x30, 0x30, "Form Abilities must inherit $65=$30 priority")
                self.assertEqual(hi & 0xFC, 0x00)
        finally:
            fx_z.close()

        # B. Goron Mask in D8 camera mismatch ($22=$0D80, $E2=$0C00): all 4 16x16 body tiles onscreen!
        fx_g = self.make_fx()
        try:
            fx_g.init_oam_frame(d8_boss=True)
            fx_g.setup_link(x=0x0D80, y=0x1370, cam_x=0x0C00, cam_y=0x1200, facing=0x06, prio65=0x30, mask=0x0B)
            fx_g.put(self.sym("Goron_Frame"), 0x02)

            res = fx_g.run_jsl(self.sym("FeatherFlip_DrawPoseHook"), db=0x0D, stop_addrs=(0x0DAA18,))
            self.assertEqual(res, 0x0DAA18)
            fx_g.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
            base_slot = (0x0190 + 0x10) // 4
            goron_slots = [fx_g.slot(base_slot + i) for i in range(4)]
            for i, (x, y, tile, attr, hi) in enumerate(goron_slots):
                self.assertNotEqual(y, 0xF0, f"Goron tile {i} must stay visible in D8 camera mismatch")
                self.assertEqual(hi & 0xFE, 0x02, f"Goron tile {i} must be clean 16x16 ($02/$03)")
                self.assertEqual(attr & 0x30, 0x30)
        finally:
            fx_g.close()

    def test_goron_mask_right_and_bottom_edge_no_wrap(self) -> None:
        # C. Right edge in normal room ($22=$01FA, $E2=$0100, delta +250): left half draws at X=242, right half hides, never wraps to left wall!
        fx_r = self.make_fx()
        try:
            fx_r.init_oam_frame(d8_boss=True)
            fx_r.setup_link(x=0x01FA, y=0x0180, cam_x=0x0100, cam_y=0x0100, facing=0x04, prio65=0x20, mask=0x0B)
            fx_r.put(self.sym("Goron_Frame"), 0x02)

            res = fx_r.run_jsl(self.sym("FeatherFlip_DrawPoseHook"), db=0x0D, stop_addrs=(0x0DAA18,))
            self.assertEqual(res, 0x0DAA18)
            fx_r.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
            base_slot = (0x0190 + 0x10) // 4
            goron_slots = [fx_r.slot(base_slot + i) for i in range(4)]
            # Slots 0 & 2 are left column (dx=0 -> x=242), slots 1 & 3 are right column (dx=16 -> 258, clipped).
            for i in (0, 2):
                x, y, _, _, hi = goron_slots[i]
                self.assertNotEqual(y, 0xF0, f"Right-edge left half tile {i} must stay visible")
                self.assertEqual(x, 242, f"Tile {i} wrapped off right edge (got x={x})")
                self.assertEqual(hi, 0x02)
            for i in (1, 3):
                _, y, _, _, _ = goron_slots[i]
                self.assertEqual(y, 0xF0, f"Right-edge clipped tile {i} must hide cleanly")
        finally:
            fx_r.close()

        # D. Bottom edge in normal room ($20=$01F4, $E8=$0100, delta +244): hides cleanly instead of wrapping to top edge!
        fx_b = self.make_fx()
        try:
            fx_b.init_oam_frame(d8_boss=True)
            fx_b.setup_link(x=0x0180, y=0x01F4, cam_x=0x0100, cam_y=0x0100, facing=0x02, prio65=0x20, mask=0x0B)
            fx_b.put(self.sym("Goron_Frame"), 0x00)

            res = fx_b.run_jsl(self.sym("FeatherFlip_DrawPoseHook"), db=0x0D, stop_addrs=(0x0DAA18,))
            self.assertEqual(res, 0x0DAA18)
            fx_b.assert_oam_guards_intact(self, check_boss_a=True, check_d8_carrier=True)
            base_slot = (0x0190 + 0x10) // 4
            for i in range(4):
                _, y, _, _, _ = fx_b.slot(base_slot + i)
                self.assertEqual(y, 0xF0, f"Bottom-edge tile {i} must hide instead of wrapping to top")
        finally:
            fx_b.close()


if __name__ == "__main__":
    unittest.main()
