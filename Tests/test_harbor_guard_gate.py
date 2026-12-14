#!/usr/bin/env python3
"""Compiled 65816 (Asar + LakeSnes) tests for the Act I harbor close.

Self-contained: assembles Sprites/NPCs/ferryman.asm and the real
Boat_TravelBlocked body from Overworld/kalyxo_boat.asm against engine stubs,
so it needs no base ROM and no Oracle_main build.

Covers (Docks guard on the shared Ferryman sprite, subtype 1):
  1. Staging: the guard cell ($00FB = tile (11,15)) is written on the $30 west
     pier before D3, after D3 until the gate-open line was seen, never during
     the intro, never in the $31 east view, and never after D3 + seen bit.
  2. Prep: Y low >= $E0 on $30/$31 selects the guard role (subtype 1) without
     claiming Ferryman_SprSlot; the ferryman row keeps its role.
  3. Wall: Link is pushed back to guardY +/- $0C inside pier columns 10-13 from
     either side, and is untouched outside them.
  4. Messages: G1 (0x256) before D3 with a cooldown; G3 (0x257) once after D3,
     which sets HarborGuardFlags bit 0; then he walks to the stop-0 boat tile
     (10,20) and becomes the ferryman (one man, scawful 2026-12-01). While he
     holds the gate the boat-stop ferryman is not staged.
  5. Ferry: F1 (0x258) before D3; F2 (0x259) offer after D3; Yes crosses, No
     shows F3 (0x25A); a forced Yes before D3 stays blocked (real
     Boat_TravelBlocked bytes).
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402
from test_glade_ambush_intro import TraceFixture, _run_asar  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

GUARD_CELL = 0x00FB  # tile (11,15)


def _cell_key(tx: int, ty: int) -> int:
    return ((((ty >> 4) << 2) + (tx >> 4)) << 8) | ((ty & 0x0F) << 4) | (tx & 0x0F)


FERRY_CELL = _cell_key(10, 20)
CELL_BASE = 0x7FDF80

SLOT = 5
SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_STATE, SPR_TIMER_A, SPR_SUBTYPE = 0x0DD0, 0x0DF0, 0x0E30
SPR_MISC_B = 0x0DB0
SPR_ACTION = 0x0D80

CRYSTALS = 0x7EF37A
GAME_STATE = 0x7EF3C5
HARBOR_FLAGS = 0x7EF307
MENU_STATE = 0x7F5F62
SPR_SLOT_VAR = 0x7F5F66
HAS_STOP = 0x7F2100
CROSS_COUNT = 0x1FF0

MSG_G1, MSG_G3, MSG_F1, MSG_F2, MSG_F3 = 0x256, 0x257, 0x258, 0x259, 0x25A


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _boat_travel_blocked_body() -> str:
    src = (ROOT / "Overworld" / "kalyxo_boat.asm").read_text(encoding="utf-8")
    body = src.split("Boat_TravelBlocked:", 1)[1].split("Boat_StartCrossingFromNpc:", 1)[0]
    return body.split("{", 1)[1].rsplit("}", 1)[0]


def _assemble(tmp: Path) -> tuple[bytes, dict[str, int]]:
    tmp.mkdir(parents=True, exist_ok=True)
    rom_path = tmp / "harbor_guard.sfc"
    asm_path = tmp / "harbor_guard.asm"

    buf = bytearray(0x400000)
    # Preimages asserted by ferryman.asm
    pc = _snes_to_pc(0x09C4A7)
    buf[pc : pc + 4] = bytes.fromhex("205EC5AB")
    pc = _snes_to_pc(0x09C59C)
    buf[pc : pc + 2] = bytes.fromhex("AB6B")
    rom_path.write_bytes(buf)

    asm_path.write_text(
        f"""lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Core/ram.asm"
namespace Oracle
{{
incsrc "Core/structs.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

NewMainSprFunction     = $06FFF8
NewSprPrepFunction     = $068EB9
NewSprRoutinesLong     = $30A000
NewSprPrepRoutinesLong = $30B000

; Overworld_LoadSprites part two ends with RTS into the PLB/RTL trampoline.
org $09C55E
  RTS

org $3A8000
Boat_TravelBlocked:
{{
{_boat_travel_blocked_body()}
}}

Boat_HasStop:
  LDA.l ${HAS_STOP:06X}
  LSR A
  RTL

Boat_StartCrossingFromDock:
  PHP : SEP #$30
  JSR Boat_TravelBlocked : BCS .blocked
  INC.w ${CROSS_COUNT:04X}
  PLP : SEC
  RTL
.blocked
  PLP : CLC
  RTL

Test_Reload:
  PHB
  JML Ferryman_OnOWReload

Test_CallBoatTravelBlocked:
  PHP : SEP #$30
  JSR Boat_TravelBlocked
  LDA.b #$00 : BCC +
  LDA.b #$01
+ PLP
  RTL

org $6B8000
incsrc "Sprites/NPCs/ferryman.asm"
}}
namespace off
""",
        encoding="utf-8",
    )
    return _run_asar(asm_path, rom_path)


class HarborGuardGateTests(unittest.TestCase):
    _td: tempfile.TemporaryDirectory[str]
    _lib: object
    _rom: bytes
    _labels: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        cls._td = tempfile.TemporaryDirectory(prefix="oos-harbor-guard-")
        cls._lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        assert cls._lib is not None
        cls._rom, cls._labels = _assemble(Path(cls._td.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    # -- fixtures ---------------------------------------------------------
    def _fx(self, *, solicit: bool = True) -> TraceFixture:
        msgs: list[tuple[str, int]] = []

        def solicited(f: TraceFixture) -> None:
            msgs.append(("solicited", (f.cpu.a & 0xFF) | ((f.cpu.y & 0xFF) << 8)))
            f.cpu.c = solicit

        def uncond(f: TraceFixture) -> None:
            msgs.append(("uncond", (f.cpu.a & 0xFF) | ((f.cpu.y & 0xFF) << 8)))

        def noop(f: TraceFixture) -> None:
            pass

        fx = TraceFixture(
            self._lib,
            self._rom,
            self._labels,
            stubs={
                0x05E1A7: ("Solicited", solicited),
                0x05E219: ("Uncond", uncond),
                0x05F91B: ("Draw", noop),
                0x1EF4F3: ("CantPass", noop),
            },
        )
        fx.msgs = msgs  # type: ignore[attr-defined]
        return fx

    def _call(self, fx: TraceFixture, label: str, **kw) -> int:
        return fx.call_jsl(self._labels[label], **kw)

    def _reload(self, fx: TraceFixture) -> None:
        self._call(fx, "Test_Reload", db=0x09, m16=False, x16=False)

    def _set_guard(self, fx: TraceFixture, link_x: int, link_y: int) -> None:
        fx.write(SPR_STATE + SLOT, 0x09)
        fx.write(SPR_Y + SLOT, 0xF0)
        fx.write(SPR_YH + SLOT, 0x0C)
        fx.write(SPR_X + SLOT, 0xB0)
        fx.write(SPR_XH + SLOT, 0x00)
        fx.write(SPR_SUBTYPE + SLOT, 0x01)
        fx.write(SPR_MISC_B + SLOT, 0xFF)
        fx.write(0x8A, 0x30)
        fx.write_w(0x22, link_x)
        fx.write_w(0x20, link_y)

    def _main(self, fx: TraceFixture) -> None:
        self._call(fx, "Ferryman_Main", x=SLOT, db=0x00, m16=False, x16=False)

    # -- 1. staging -------------------------------------------------------
    def test_guard_staged_on_west_pier_before_and_after_d3_until_seen(self) -> None:
        cases = (
            # gs, crystals, flags, view, area, expect_guard
            (2, 0x00, 0x00, 0x00, 0x30, True),   # before D3
            (2, 0x00, 0x00, 0x00, 0x31, True),   # wide area parent
            (2, 0x40, 0x00, 0x00, 0x30, True),   # D3 done, G3 not yet seen
            (2, 0x40, 0x01, 0x00, 0x30, False),  # D3 + seen: stepped aside
            (2, 0x00, 0x00, 0x02, 0x30, False),  # east subscreen view
            (0, 0x00, 0x00, 0x00, 0x30, False),  # intro arrival untouched
            (1, 0x00, 0x00, 0x00, 0x30, False),
            (2, 0x00, 0x00, 0x00, 0x33, False),  # not the Docks
        )
        for gs, crystals, flags, view, area, expect in cases:
            fx = self._fx()
            try:
                fx.write(GAME_STATE, gs)
                fx.write(CRYSTALS, crystals)
                fx.write(HARBOR_FLAGS, flags)
                fx.write(0x0FBD, view)
                fx.write(0x8A, area)
                fx.write(0x1B, 0x00)
                self._reload(fx)
                got = fx.read(CELL_BASE + GUARD_CELL)
                self.assertEqual(
                    got, 0xD1 if expect else 0x00,
                    f"gs={gs} crystals=${crystals:02X} flags=${flags:02X} "
                    f"view=${view:02X} area=${area:02X}",
                )
            finally:
                fx.close()

    def test_one_man_boat_stop_empty_while_guarding(self) -> None:
        cases = (
            # gs, crystals, flags, expect_guard, expect_ferry
            (2, 0x00, 0x00, True, False),   # before D3: only the gate man
            (2, 0x40, 0x00, True, False),   # D3 done, G3 not yet seen
            (2, 0x40, 0x01, False, True),   # after G3: he is at the boat
            (0, 0x00, 0x00, False, True),   # intro arrival unchanged
        )
        for gs, crystals, flags, guard, ferry in cases:
            fx = self._fx()
            try:
                fx.write(GAME_STATE, gs)
                fx.write(CRYSTALS, crystals)
                fx.write(HARBOR_FLAGS, flags)
                fx.write(0x8A, 0x30)
                self._reload(fx)
                msg = f"gs={gs} crystals=${crystals:02X} flags=${flags:02X}"
                self.assertEqual(fx.read(CELL_BASE + GUARD_CELL), 0xD1 if guard else 0x00, msg)
                self.assertEqual(fx.read(CELL_BASE + FERRY_CELL), 0xD1 if ferry else 0x00, msg)
            finally:
                fx.close()

    def test_guard_staging_keeps_authored_cells(self) -> None:
        fx = self._fx()
        try:
            fx.write(GAME_STATE, 2)
            fx.write(0x8A, 0x30)
            fx.write(CELL_BASE + GUARD_CELL, 0x99)
            self._reload(fx)
            self.assertEqual(fx.read(CELL_BASE + GUARD_CELL), 0x99, "authored actor preserved")
        finally:
            fx.close()
        fx = self._fx()
        try:
            fx.write(GAME_STATE, 2)
            fx.write(0x1B, 0x01)  # indoors
            fx.write(0x8A, 0x30)
            self._reload(fx)
            self.assertEqual(fx.read(CELL_BASE + GUARD_CELL), 0x00)
        finally:
            fx.close()

    # -- 2. prep ----------------------------------------------------------
    def test_prep_selects_guard_role_without_claiming_ferry_slot(self) -> None:
        fx = self._fx()
        try:
            fx.write(0x8A, 0x30)
            fx.write(SPR_Y + SLOT, 0xF0)
            fx.write(SPR_SUBTYPE + SLOT, 0x77)
            fx.write(SPR_SLOT_VAR, 0xAA)
            self._call(fx, "Ferryman_Prep", x=SLOT, db=0x06)
            self.assertEqual(fx.read(SPR_SUBTYPE + SLOT), 0x01)
            self.assertEqual(fx.read(SPR_SLOT_VAR), 0xAA, "guard must not claim Ferryman_SprSlot")
        finally:
            fx.close()
        for area, y_low in ((0x30, 0x40), (0x31, 0x40), (0x99, 0xF0), (0xA0, 0xD0)):
            fx = self._fx()
            try:
                fx.write(0x8A, area)
                fx.write(SPR_Y + SLOT, y_low)
                fx.write(SPR_SUBTYPE + SLOT, 0x77)
                fx.write(SPR_SLOT_VAR, 0xAA)
                self._call(fx, "Ferryman_Prep", x=SLOT, db=0x06)
                self.assertEqual(fx.read(SPR_SUBTYPE + SLOT), 0x00, f"area ${area:02X} Y ${y_low:02X}")
                self.assertEqual(fx.read(SPR_SLOT_VAR), SLOT)
            finally:
                fx.close()

    # -- 3/4. wall and guard lines ---------------------------------------
    def test_wall_pushes_link_back_from_both_sides_inside_pier_columns(self) -> None:
        for link_x in (0x00A0, 0x00B8, 0x00DF):
            for start_y, want_y in (
                (0x0CF4, 0x0CFC),  # south-of-centre overlap -> south face
                (0x0CF0, 0x0CFC),  # exact overlap resolves south
                (0x0CE8, 0x0CE4),  # north overlap -> north face
                (0x0CFF, 0x0CFF),  # already past the south face edge
                (0x0CE3, 0x0CE3),  # more than $0C north: not touching
            ):
                fx = self._fx()
                try:
                    fx.write(GAME_STATE, 2)
                    self._set_guard(fx, link_x, start_y)
                    self._main(fx)
                    self.assertEqual(
                        fx.read_w(0x20), want_y,
                        f"LinkX=${link_x:04X} startY=${start_y:04X}",
                    )
                    self.assertEqual(fx.read_w(0x22), link_x)
                finally:
                    fx.close()

    def test_wall_ignores_link_outside_pier_columns_or_band(self) -> None:
        for link_x, link_y in ((0x009F, 0x0CF0), (0x00E0, 0x0CF0), (0x00B8, 0x0D10), (0x00B8, 0x0CD0)):
            fx = self._fx()
            try:
                fx.write(GAME_STATE, 2)
                self._set_guard(fx, link_x, link_y)
                self._main(fx)
                self.assertEqual(fx.read_w(0x20), link_y, f"({link_x:04X},{link_y:04X})")
                self.assertEqual(fx.msgs, [], f"({link_x:04X},{link_y:04X}) must stay silent")  # type: ignore[attr-defined]
                self.assertEqual(fx.read(SPR_STATE + SLOT), 0x09)
            finally:
                fx.close()

    def test_g1_before_d3_has_cooldown_and_guard_stays(self) -> None:
        fx = self._fx()
        try:
            fx.write(GAME_STATE, 2)
            fx.write(CRYSTALS, 0x00)
            self._set_guard(fx, 0x00B8, 0x0D00)  # near, not touching
            self._main(fx)
            self.assertEqual(fx.msgs, [("uncond", MSG_G1)])  # type: ignore[attr-defined]
            self.assertEqual(fx.read(SPR_TIMER_A + SLOT), 0x60)
            self.assertEqual(fx.read(SPR_STATE + SLOT), 0x09)
            self.assertEqual(fx.read(HARBOR_FLAGS) & 0x01, 0x00)
            self._main(fx)  # cooldown running
            self.assertEqual(len(fx.msgs), 1)  # type: ignore[attr-defined]
            fx.write(SPR_TIMER_A + SLOT, 0x00)
            self._main(fx)
            self.assertEqual(len(fx.msgs), 2)  # type: ignore[attr-defined]
            self.assertEqual(fx.msgs[-1], ("uncond", MSG_G1))  # type: ignore[attr-defined]
        finally:
            fx.close()

    def test_g3_after_d3_once_then_walks_to_boat_and_becomes_ferryman(self) -> None:
        fx = self._fx()
        try:
            fx.write(GAME_STATE, 2)
            fx.write(CRYSTALS, 0x40)
            fx.write(HAS_STOP, 1)
            fx.write(SPR_SLOT_VAR, 0xAA)
            self._set_guard(fx, 0x00B8, 0x0D00)
            self._main(fx)
            self.assertEqual(fx.msgs, [("uncond", MSG_G3)])  # type: ignore[attr-defined]
            self.assertEqual(fx.read(HARBOR_FLAGS) & 0x01, 0x01)
            self.assertEqual(fx.read(SPR_STATE + SLOT), 0x09, "he stays, walking")
            self.assertEqual(fx.read(SPR_ACTION + SLOT), 0x01)
            frames = 0
            while fx.read(SPR_SUBTYPE + SLOT) == 0x01 and frames < 200:
                self._main(fx)
                frames += 1
            self.assertLess(frames, 200, "never reached the boat")
            self.assertEqual(len(fx.msgs), 1, "no lines while walking")  # type: ignore[attr-defined]
            self.assertEqual(fx.read(SPR_X + SLOT), 0xA0)
            self.assertEqual(fx.read(SPR_XH + SLOT), 0x00)
            self.assertEqual(fx.read(SPR_Y + SLOT) | (fx.read(SPR_YH + SLOT) << 8), 0x0D40)
            self.assertEqual(fx.read(SPR_ACTION + SLOT), 0x00)
            self.assertEqual(fx.read(SPR_MISC_B + SLOT), 0xFF)
            self.assertEqual(fx.read(SPR_SLOT_VAR), SLOT, "claims the ferryman slot")
            # Now he is the ferryman: talking offers F2.
            fx.write(MENU_STATE, 0x00)
            self._main(fx)
            self.assertEqual(fx.msgs[-1], ("solicited", MSG_F2))  # type: ignore[attr-defined]
            # Next screen load: gate-open line seen, so only the boat stop is staged.
            fx.write(CELL_BASE + GUARD_CELL, 0x00)
            fx.write(CELL_BASE + FERRY_CELL, 0x00)
            fx.write(0x0FBD, 0x00)
            fx.write(0x1B, 0x00)
            self._reload(fx)
            self.assertEqual(fx.read(CELL_BASE + GUARD_CELL), 0x00)
            self.assertEqual(fx.read(CELL_BASE + FERRY_CELL), 0xD1)
        finally:
            fx.close()

    # -- 5. ferry ---------------------------------------------------------
    def _ferry_setup(self, fx: TraceFixture, crystals: int, has_stop: int = 1) -> None:
        fx.write(GAME_STATE, 2)
        fx.write(CRYSTALS, crystals)
        fx.write(HAS_STOP, has_stop)
        fx.write(0x8A, 0x30)
        fx.write(SPR_STATE + SLOT, 0x09)
        fx.write(SPR_Y + SLOT, 0x40)
        fx.write(SPR_YH + SLOT, 0x0D)
        fx.write(SPR_X + SLOT, 0xA0)
        fx.write(MENU_STATE, 0x00)
        self._call(fx, "Ferryman_Prep", x=SLOT, db=0x06)
        self.assertEqual(fx.read(SPR_SUBTYPE + SLOT), 0x00)

    def test_ferryman_closed_before_d3_shows_f1_and_never_offers(self) -> None:
        fx = self._fx()
        try:
            self._ferry_setup(fx, 0x00)
            self._main(fx)
            self.assertEqual(fx.msgs, [("solicited", MSG_F1)])  # type: ignore[attr-defined]
            self.assertEqual(fx.read(MENU_STATE), 0x00, "no Yes/No menu before D3")
        finally:
            fx.close()

    def test_ferryman_after_d3_offers_f2_yes_crosses_no_shows_f3(self) -> None:
        # Offer
        fx = self._fx()
        try:
            self._ferry_setup(fx, 0x40)
            self._main(fx)
            self.assertEqual(fx.msgs, [("solicited", MSG_F2)])  # type: ignore[attr-defined]
            self.assertEqual(fx.read(MENU_STATE), 0x01)
            # Yes ($1CE8 == 0): real Boat_TravelBlocked allows it after D3.
            fx.write(0x10, 0x09)
            fx.write(0x1CE8, 0x00)
            self._main(fx)
            self.assertEqual(fx.read(CROSS_COUNT), 0x01)
            self.assertEqual(fx.read(MENU_STATE), 0x03)
        finally:
            fx.close()
        # No
        fx = self._fx()
        try:
            self._ferry_setup(fx, 0x40)
            self._main(fx)
            self.assertEqual(fx.read(MENU_STATE), 0x01)
            fx.write(0x10, 0x09)
            fx.write(0x1CE8, 0x01)
            self._main(fx)
            self.assertEqual(fx.msgs[-1], ("uncond", MSG_F3))  # type: ignore[attr-defined]
            self.assertEqual(fx.read(CROSS_COUNT), 0x00)
            self.assertEqual(fx.read(MENU_STATE), 0x00)
        finally:
            fx.close()

    def test_forced_yes_before_d3_stays_blocked_by_real_travel_gate(self) -> None:
        fx = self._fx()
        try:
            self._ferry_setup(fx, 0x00)
            fx.write(MENU_STATE, 0x01)  # as if a Yes/No dialog had been open
            fx.write(0x10, 0x09)
            fx.write(0x1CE8, 0x00)
            self._main(fx)
            self.assertEqual(fx.read(CROSS_COUNT), 0x00)
            self.assertEqual(fx.msgs[-1], ("uncond", MSG_F3))  # type: ignore[attr-defined]
            self.assertEqual(fx.read(MENU_STATE), 0x00)
        finally:
            fx.close()

    def test_boat_travel_blocked_needs_d3_crystal(self) -> None:
        for crystals, blocked in ((0x00, 1), (0x10, 1), (0x40, 0), (0x50, 0)):
            fx = self._fx()
            try:
                fx.write(GAME_STATE, 2)
                fx.write(CRYSTALS, crystals)
                self._call(fx, "Test_CallBoatTravelBlocked", a=0xAA, db=0x00)
                self.assertEqual(fx.cpu.a & 0xFF, blocked, f"crystals=${crystals:02X}")
            finally:
                fx.close()


if __name__ == "__main__":
    unittest.main()
