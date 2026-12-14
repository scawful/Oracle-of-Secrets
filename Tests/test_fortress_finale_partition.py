"""Partition contract tests separating Fortress/Sanctum GBC (Lane A) from
Kalyxo Siege / Finale Cutscenes (Lane B).
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
ROM_PATH = Path(os.environ.get("OOS_TEST_ROM") or (ROOT / "Roms" / "oos168x.sfc"))
SYM_PATH = Path(os.environ.get("OOS_TEST_SYM") or (ROOT / "Roms" / "oos168x.sym"))


def snes_to_pc(address: int) -> int:
    bank = (address >> 16) & 0x7F
    offset = address & 0x7FFF
    return (bank << 15) | offset


def load_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    section = None
    for raw in sym_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("["):
            section = line
            continue
        if section == "[labels]":
            m = re.fullmatch(r"([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)", line)
            if m:
                labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


class FortressFinalePartitionContractTests(unittest.TestCase):
    def test_ganondorf_boss_decoupled_from_cutscenes(self) -> None:
        ganondorf = (ROOT / "Sprites" / "Bosses" / "ganondorf.asm").read_text(encoding="utf-8")
        self.assertNotIn("finale_seed_raise.asm", ganondorf)
        self.assertNotIn("finale_triforce_speech.asm", ganondorf)

        cutscenes = (ROOT / "Core" / "finale_cutscenes.asm").read_text(encoding="utf-8")
        self.assertIn("org $6DE000", cutscenes)
        self.assertIn('incsrc "Core/finale_seed_raise.asm"', cutscenes)
        self.assertIn("assert pc() <= $6DE300", cutscenes)

        oracle_main = (ROOT / "Oracle_main.asm").read_text(encoding="utf-8")
        self.assertIn('incsrc "Core/finale_cutscenes.asm"', oracle_main)

    def test_breach_portal_decoupled_from_boss_checkpoint(self) -> None:
        portal = (ROOT / "Overworld" / "finale_breach_portal.asm").read_text(encoding="utf-8")
        self.assertNotIn("FinaleContinue_LoadCheckpointOrWorld:", portal)
        self.assertNotIn("FinaleContinueCheckpoint =", portal)
        self.assertIn("FinaleBreach_TrySpotWarp:", portal)
        # FinaleBreach_IsUnlocked moved to the bank $6C Keep gate (30aa3deda).
        self.assertIn("FinaleBreach_IsUnlocked lives in Overworld/ganondorf_keep_gate.asm", portal)
        keep_gate = (ROOT / "Overworld" / "ganondorf_keep_gate.asm").read_text(encoding="utf-8")
        self.assertIn("FinaleBreach_IsUnlocked:", keep_gate)

        ckpt = (ROOT / "Sprites" / "Bosses" / "finale_boss_checkpoint.asm").read_text(encoding="utf-8")
        self.assertIn("FinaleContinueCheckpoint = $7EC139", ckpt)
        self.assertIn("!FinaleContinue_Magic    = $A5", ckpt)
        self.assertIn("FinaleContinue_LoadCheckpointOrWorld:", ckpt)

        ow = (ROOT / "Overworld" / "overworld.asm").read_text(encoding="utf-8")
        self.assertIn('incsrc "Overworld/finale_breach_portal.asm"', ow)
        self.assertIn('incsrc "Sprites/Bosses/finale_boss_checkpoint.asm"', ow)

    def test_compiled_symbols_and_hooks_when_present(self) -> None:
        if not (ROM_PATH.is_file() and SYM_PATH.is_file()):
            self.skipTest("Compiled ROM/symbols not present")
        rom = ROM_PATH.read_bytes()
        labels = load_symbols(SYM_PATH)

        def sym(name: str) -> int:
            for candidate in (name, f"Oracle_{name}"):
                if candidate in labels:
                    return labels[candidate]
            raise KeyError(name)

        hold_step = sym("FinaleSeed_HoldStep")
        fade_step = sym("FinaleSeed_FadeStep")
        self.assertGreaterEqual(hold_step, 0x6DE000)
        self.assertLess(hold_step, 0x6E0000)
        self.assertGreaterEqual(fade_step, 0x6DE000)
        self.assertLess(fade_step, 0x6E0000)

        ganon_long = sym("Sprite_Ganondorf_Long")
        beast_init = sym("Beast_Init")
        self.assertGreaterEqual(ganon_long, 0x2A8000)
        self.assertLess(ganon_long, 0x2B0000)
        self.assertGreaterEqual(beast_init, 0x2A8000)
        self.assertLess(beast_init, 0x2B0000)

        ckpt = sym("FinaleContinue_LoadCheckpointOrWorld")
        breach = sym("FinaleBreach_IsUnlocked")
        self.assertGreaterEqual(ckpt, 0x348000)
        self.assertLess(ckpt, 0x34BC00)
        # 30aa3deda moved FinaleBreach_IsUnlocked into the bank $6C overworld
        # slice ($6CA000-$6CA7FF, Overworld/overworld.asm) with the Keep gates;
        # bank $34 had 8 bytes left.
        self.assertGreaterEqual(breach, 0x6CA000)
        self.assertLess(breach, 0x6CA800)

        def expected_jsl(target: int) -> bytes:
            return bytes([0x22, target & 0xFF, (target >> 8) & 0xFF, (target >> 16) & 0xFF])

        self.assertEqual(rom[snes_to_pc(0x02A164):snes_to_pc(0x02A164) + 4], expected_jsl(hold_step))
        self.assertEqual(rom[snes_to_pc(0x02A173):snes_to_pc(0x02A173) + 4], expected_jsl(fade_step))
        self.assertEqual(rom[snes_to_pc(0x028192):snes_to_pc(0x028192) + 4], bytes([0x5C, ckpt & 0xFF, (ckpt >> 8) & 0xFF, (ckpt >> 16) & 0xFF]))


if __name__ == "__main__":
    unittest.main()
