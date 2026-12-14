#!/usr/bin/env python3
"""J-02 regression: Deku Link must not draw a vanilla weapon (small sword) piece.

Report (promo review 2026-12-14): a small sword sprite shows up during Deku Flower / Deku
form.  Cause: vanilla LinkOAM_NoAux ($0DA5CE) decides whether the weapon is drawn.  The
Oracle patch at $0DA5EA (CMP #$000A -> #$0009) only removes the *unconditional* route for
$5D == $0A.  Five other predicates ($0308, $03EF|$0360, $037A & $3D, $0301 & $93,
$3A.7) still reach LinkOAM_SetWeaponVRAMOffsets, the dropped-freefall Recoil pose ($05)
holds real sword tiles in LinkOAM_WeaponGFXIndex, and a burrowed flower Deku ($4B == $0C)
hides the body but the weapon path never looks at $4B, so a lone sword piece draws.

The fix lives in WolfDig_FilterShovelWeapon (Masks/wolf_mask.asm), the existing hook on
LinkOAM_SetWeaponVRAMOffsets ($0DAB6E): Deku ($02B2 == 1) with $5D == $0A or $4B == $0C
takes the vanilla .fail path (SEC : RTS), so no weapon OAM is queued.

This test runs, on LakeSnes, the vanilla LinkOAM_NoAux ($0DA5CE-$0DA63C, transcribed from
usdasm bank_0D with a size assert) plus the *real* source text of the Oracle sword-hide patch
and of WolfDig_FilterShovelWeapon, and checks whether control reaches .continue_with_weapon
(a weapon tile would be drawn) or LinkOAM_DrawShield (no weapon).

Fixture, not earned play: WRAM is set by hand; no ROM image, savestate or battery is used.
"""
from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
from test_mask_abilities_phase2 import _run_until  # noqa: E402

NOAUX = 0x0DA5CE
CONTINUE_WITH_WEAPON = 0x0DA63D  # weapon OAM would be drawn
DRAW_SHIELD = 0x0DA780  # LinkOAM_DrawShield: no weapon
WEAPON_GFX_INDEX = 0x0D8AF1
RECOIL_STEP = 0x76  # first LinkOAM_AnimationStepDataOffsets entry of pose $05 (Recoil)

NOAUX_ASM = """
org $0DA5CE
LinkOAM_NoAux:
  LDA.w $0309 : AND.w #$0004 : BEQ .always_taken
  JSR LinkOAM_UnusedWeaponSettings : BRA .skip_sword_vram
.always_taken
  LDA.b $5D : AND.w #$00FF
  CMP.w #$0008 : BEQ .check_sword
  CMP.w #$0009 : BEQ .check_sword
  CMP.w #$000A : BEQ .check_sword
  CMP.w #$0003 : BEQ .check_sword
  CMP.w #$001E : BEQ .check_sword
  LDA.w $0308 : AND.w #$00FF : BNE .check_sword
  LDA.w $03EF : ORA.w $0360 : AND.w #$00FF : BNE .check_sword
  LDA.w $0301 : AND.w #$0040 : BNE .skip_sword_vram
  LDA.w $037A : AND.w #$003D : BNE .using_some_item
  LDA.w $0301 : AND.w #$0093 : BNE .using_some_item
  LDA.b $3A : AND.w #$0080 : BEQ .skip_sword_vram
.check_sword
  LDA.l $7EF359 : INC A : AND.w #$00FE : BEQ .skip_sword_vram
.using_some_item
  JSR LinkOAM_SetWeaponVRAMOffsets : BCC .continue_with_weapon
.skip_sword_vram
  BRL LinkOAM_DrawShield
.continue_with_weapon
assert pc() == $0DA63D, "vanilla LinkOAM_NoAux transcription changed size"
"""


def _lines_after(path: Path, marker: str, count: int) -> str:
    lines = path.read_text().splitlines()
    i = next(n for n, ln in enumerate(lines) if ln.strip() == marker)
    return "\n".join(lines[i + 1 : i + 1 + count]) + "\n"


def _extract_block(path: Path, start_marker: str) -> str:
    lines = path.read_text().splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip().startswith(start_marker))
    depth = 0
    seen = False
    for i in range(start, len(lines)):
        depth += lines[i].count("{") - lines[i].count("}")
        seen = seen or "{" in lines[i]
        if seen and depth == 0:
            return "\n".join(lines[start : i + 1]) + "\n"
    raise RuntimeError(f"unclosed block {start_marker}")


def _assemble(folder: Path) -> bytes:
    image = bytearray(b"\x00" * 0x400000)
    rom = folder / "fixture.sfc"
    # Oracle's real sword-hide patch (org $0DA5EA + its CMP), taken from the source text.
    hide = _lines_after(ROOT / "Masks/mask_routines.asm", "; Hide sword while deku hover", 2)
    wolf = _extract_block(ROOT / "Masks/wolf_mask.asm", "WolfDig_FilterShovelWeapon:")
    asm = folder / "fixture.asm"
    asm.write_text(
        f"""lorom
LinkOAM_SetWeaponVRAMOffsets = $0DAB6E
LinkOAM_DrawShield = $0DA780
LinkOAM_UnusedWeaponSettings = $0DADB6
{NOAUX_ASM}
{hide}
; vanilla LinkOAM_SetWeaponVRAMOffsets: preamble is replaced by the hook, tail kept
org $0DAB6E
  JML WolfDig_FilterShovelWeapon
org $0DAB72
  LDA.w ${WEAPON_GFX_INDEX:04X},Y : AND.w #$00FF : CMP.w #$00FF : BEQ .fail
  CLC : RTS
org $0DABC8
.fail
  SEC : RTS
org $3A8000
{wolf}
"""
    )
    rom.write_bytes(image)
    r = subprocess.run(
        ["asar", "--no-title-check", "--fix-checksum=off", str(asm), str(rom)],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(r.stdout + r.stderr)
    return rom.read_bytes()


class DekuSwordOamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.rom = bytearray(_assemble(Path(cls.tmp.name)))
        # Recoil pose carries a real sword tile ($08) in vanilla LinkOAM_WeaponGFXIndex.
        pc = 0x0D * 0x8000 + (WEAPON_GFX_INDEX & 0x7FFF) + RECOIL_STEP
        cls.rom[pc] = 0x08
        cls.lib = load_lakesnes_lib(lakesnes=find_lakesnes(), cpu_cls=Cpu)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def _draws(self, **wram: int) -> str:
        f = Fixture(self.lib, bytes(self.rom), {})
        try:
            f.put(0x7EF359, 0x01)  # Fighter sword owned
            f.put(0x02, RECOIL_STEP)
            for addr, val in wram.items():
                f.put(int(addr[1:], 16), val)
            stop = _run_until(
                f, NOAUX, db=0x0D, m16=True, x16=True, long_return=False,
                stop_addrs=(CONTINUE_WITH_WEAPON, DRAW_SHIELD),
            )
            self.assertIn(stop & 0x7FFFFF, (CONTINUE_WITH_WEAPON, DRAW_SHIELD), hex(stop))
            return "weapon" if stop & 0x7FFFFF == CONTINUE_WITH_WEAPON else "no_weapon"
        finally:
            pass

    # Deku Link ($02B2 == 1)
    def test_deku_hover_drop_with_b_held_draws_no_sword(self):
        self.assertEqual(self._draws(a02B2=1, a5D=0x0A, a70=3, a3A=0x80), "no_weapon")

    def test_deku_hover_with_item_flags_draws_no_sword(self):
        for label, w in (
            ("037A", dict(a037A=1)),
            ("0301", dict(a0301=1)),
            ("0308", dict(a0308=1)),
            ("0360", dict(a0360=1)),
            ("03EF", dict(a03EF=1)),
        ):
            with self.subTest(flag=label):
                self.assertEqual(self._draws(a02B2=1, a5D=0x0A, a70=3, **w), "no_weapon")

    def test_deku_burrowed_invisible_draws_no_sword(self):
        self.assertEqual(self._draws(a02B2=1, a5D=0x00, a4B=0x0C, a3A=0x80), "no_weapon")

    # Unchanged controls
    def test_human_with_b_held_still_draws_sword(self):
        self.assertEqual(self._draws(a02B2=0, a5D=0x00, a3A=0x80), "weapon")

    def test_human_in_quake_state_with_b_held_still_draws_sword(self):
        self.assertEqual(self._draws(a02B2=0, a5D=0x0A, a3A=0x80), "weapon")

    def test_wolf_shovel_still_suppressed(self):
        self.assertEqual(self._draws(a02B2=3, a5D=0x00, a037A=1), "no_weapon")

    def test_wolf_without_shovel_unchanged(self):
        self.assertEqual(self._draws(a02B2=3, a5D=0x00, a3A=0x80), "weapon")


if __name__ == "__main__":
    unittest.main()
