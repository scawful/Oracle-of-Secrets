"""Regression tests for clearing Link drag offsets in Sprite_Main ($068350).

Verifies that Core/patches.asm replaces the Submodule ($11) BNE +$0C branch at
$06:8350..$06:8351 with BNE +$00 (db $D0, $00), preserving the exact 5-cycle
$11==0 timing (zero OPHCT RNG drift) while unconditionally running STZ $0B7C..$0B7F
at $06:8352..$06:835D so transient sprite drag (such as Anti-Kirby suction or
DebirandoPit) never latches across spiral-stair or other dungeon transitions.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PATCHES_ASM = ROOT / "Core/patches.asm"

VANILLA_06834E_TO_06835D = bytes([
    0xA5, 0x11,        # LDA.b $11
    0xD0, 0x0C,        # BNE .dont_reset_drag
    0x9C, 0x7C, 0x0B,  # STZ.w $0B7C
    0x9C, 0x7D, 0x0B,  # STZ.w $0B7D
    0x9C, 0x7E, 0x0B,  # STZ.w $0B7E
    0x9C, 0x7F, 0x0B,  # STZ.w $0B7F
])


def _find_asar() -> str | None:
    """Locate the Asar binary on PATH or in the standard sibling checkout."""
    found = shutil.which("asar")
    if found:
        return found
    candidate = ROOT.parent.parent / "third_party/asar-repo/build/asar/bin/asar"
    if candidate.is_file():
        return str(candidate)
    return None


def _snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0x7F
    offset = addr & 0xFFFF
    return bank * 0x8000 + (offset - 0x8000)


class SpriteMainDragResetPatchTest(unittest.TestCase):
    def test_patches_asm_contains_guarded_zero_branch_hook(self):
        src = PATCHES_ASM.read_text(encoding="utf-8")
        self.assertIn('assert read4($06834E) == $0CD011A5', src)
        self.assertIn(
            'org $068350 ; @hook module=Core name=SpriteMain_AlwaysResetDrag '
            'kind=patch expected_m=8 expected_x=8 expected_exit_m=8 '
            'expected_exit_x=8 protected_size=2',
            src,
        )
        self.assertIn('  db $D0, $00\nassert pc() == $068352', src)

    def test_asar_emits_exact_bne0_and_keeps_lda_and_stz_tail(self):
        asar = _find_asar()
        self.assertIsNotNone(asar, "asar binary not found")
        pc_start = _snes_to_pc(0x06834E)
        with tempfile.TemporaryDirectory() as td:
            asm_path = Path(td) / "drag_reset.asm"
            rom_path = Path(td) / "drag_reset.sfc"
            buf = bytearray(b"\x00" * 0x100000)
            buf[pc_start : pc_start + len(VANILLA_06834E_TO_06835D)] = VANILLA_06834E_TO_06835D
            rom_path.write_bytes(buf)
            asm_path.write_text(
                "lorom\n"
                'assert read4($06834E) == $0CD011A5, "Sprite_Main drag-reset branch moved"\n'
                "org $068350\n"
                "  db $D0, $00\n"
                "assert pc() == $068352\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [asar, "--no-title-check", str(asm_path), str(rom_path)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            out = rom_path.read_bytes()
            expected = bytes([0xA5, 0x11, 0xD0, 0x00]) + VANILLA_06834E_TO_06835D[4:]
            self.assertEqual(out[pc_start : pc_start + len(expected)], expected)


if __name__ == "__main__":
    unittest.main()
