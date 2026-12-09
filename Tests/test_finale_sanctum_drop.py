#!/usr/bin/env python3
"""Finale hand-off into Sanctum $0000 (finale proof 2026-12-09, RC 44f26ff6).

1. After the Song of Healing, Kydreeok room $0002 opens a plate pit whose holewarp
   ($00) is the only way into Ganondorf's Sanctum. Room $0002 has $0414 == 3, so
   SkyElev_TryUpperDrop_Near's generic fallback turned the fall into a hop onto
   $EE=1 (Map B there is all $1C, the vanilla BG1 overlay mask). The fallback must
   treat a $1C cell as "no deck" and let the pit fall; SkyRoom_DualTierList rooms
   keep their probe unchanged.
2. Ganondorf's collapse pits in $0000 must cost a heart and respawn in $0000
   (like the Keep's $012C), not drop Link to the Fortress shaft via holewarp $10.
   $0002 must stay out of the table, or its plate would never warp.

Optional compiled check: set OOS_FINALE_ROM to a built ROM with its .sym beside it.
"""
from __future__ import annotations

import os
import re
import struct
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _try_upper_drop() -> str:
    asm = (REPO / "Dungeons/sky_elevation.asm").read_text()
    m = re.search(r"SkyElev_TryUpperDrop_Near:\n\{(.*?)\n\}", asm, flags=re.S)
    assert m, "SkyElev_TryUpperDrop_Near not found"
    return m.group(1)


def _pit_rooms() -> list[int]:
    asm = (REPO / "Dungeons/sky_pit_damage.asm").read_text()
    m = re.search(r"RoomsWithPitDamage_Ext:(.*?)RoomsWithPitDamage_Ext_end:", asm, flags=re.S)
    assert m, "RoomsWithPitDamage_Ext not found"
    body = re.sub(r";[^\n]*", "", m.group(1))
    body = re.sub(r"Glacia_PitRooms(_end)?:", "", body)
    return [int(w, 16) for w in re.findall(r"\$([0-9A-Fa-f]{4})", body)]


class FinaleSanctumDropTests(unittest.TestCase):
    def test_fallback_treats_overlay_mask_as_real_pit(self) -> None:
        body = _try_upper_drop()
        fallback, _, dual = body.partition("\n.dual_ok")
        self.assertIn("LDA.l $7E0414 : CMP.b #$03 : BNE .no_near", fallback)
        self.assertRegex(fallback, r"LDA\.l \$7F3000,X\s*\n\s*SEP #\$10\s*\n\s*CMP\.b #\$1C : BNE \.probed[^\n]*\n\.no_near\n\s*CLC : RTS")
        self.assertNotIn("#$1C", dual, "DualTierSky rooms keep their original Map B probe")
        self.assertIn("CMP.b #$20 : BEQ .no", dual)

    def test_sanctum_pits_respawn_and_kydreeok_plate_warps(self) -> None:
        rooms = _pit_rooms()
        self.assertIn(0x0000, rooms, "Sanctum $0000 collapse pits must use pit damage")
        self.assertIn(0x012C, rooms)
        self.assertNotIn(0x0002, rooms, "Kydreeok $0002 plate must keep its holewarp to $0000")
        asm = (REPO / "Dungeons/sky_pit_damage.asm").read_text()
        on = int(re.search(r"!PIT_DAMAGE_EXT_WORDS = (\d+)\n\s*else", asm).group(1))
        off = int(re.search(r"else[^\n]*\n(?:\s*;[^\n]*\n)*\s*!PIT_DAMAGE_EXT_WORDS = (\d+)", asm).group(1))
        # rooms holds both branches: Glacia on (5 rooms) and off (AF/BF only).
        self.assertEqual(on, len(rooms) - 2)
        self.assertEqual(off, len(rooms) - 5)

    @unittest.skipUnless(os.environ.get("OOS_FINALE_ROM"), "OOS_FINALE_ROM not set")
    def test_compiled_table(self) -> None:
        rom_path = Path(os.environ["OOS_FINALE_ROM"])
        rom = rom_path.read_bytes()
        labels = {}
        for line in rom_path.with_suffix(".sym").read_text(errors="replace").splitlines():
            parts = line.split()
            if len(parts) == 2 and re.fullmatch(r"[0-9A-Fa-f]{2}:[0-9A-Fa-f]{4}", parts[0]):
                labels.setdefault(parts[1].removeprefix("Oracle_"), int(parts[0].replace(":", ""), 16))

        def pc(addr: int) -> int:
            return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)

        start, end = pc(labels["RoomsWithPitDamage_Ext"]), pc(labels["RoomsWithPitDamage_Ext_end"])
        words = [struct.unpack_from("<H", rom, o)[0] for o in range(start, end, 2)]
        self.assertIn(0x0000, words)
        self.assertNotIn(0x0002, words)


if __name__ == "__main__":
    unittest.main()
