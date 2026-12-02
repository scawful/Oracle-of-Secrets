#!/usr/bin/env python3
"""Guard every DFR1 kit against solid-wall tile_types on Passage_* doorway throats.

DFR1 door stamps draw an open doorway throat char (row 0 cols 2..3 of Passage_S,
row 3 cols 2..3 of Passage_N, rows 2..3 col 3 of Passage_W, rows 2..3 col 0 of
Passage_E). If a kit marks that throat char as solid (e.g. 0x01 instead of 0x00),
COLMAPA blocks the threshold right in front of the exit trigger (softlocking
rooms like Royal Crypt $0113, Triforce Sanctuary $000/$010, and Zora/Jabu $105/$130..$134).
"""
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
KITS_DIR = REPO / "Dungeons/Data/kits"


class Dfr1DoorThroatCollisionTests(unittest.TestCase):
    def test_all_dfr1_passage_throats_are_walkable(self) -> None:
        failures: list[str] = []
        checked = 0
        for kf in sorted(KITS_DIR.glob("*.kit.json")):
            kit = json.loads(kf.read_text(encoding="utf-8"))
            tt = kit.get("tile_types") or {}
            df = kit.get("door_frames")
            if not isinstance(df, dict):
                continue
            df_json = REPO / df.get("json", "")
            df_asm = df_json.with_name(
                df_json.name.replace("_door_frames.json", "_door_patterns.asm")
            )
            if not df_asm.exists():
                continue
            checked += 1
            lines = df_asm.read_text(encoding="utf-8").splitlines()
            throats: set[tuple[str, str]] = set()
            for idx, line in enumerate(lines):
                if "Passage_N:" in line:
                    ws = [
                        int(w.strip().lstrip("$"), 16) & 0x3FF
                        for w in lines[idx + 4].split("dw", 1)[1].split(",")
                    ]
                    throats.add(("N", f"{ws[2]:03X}"))
                    throats.add(("N", f"{ws[3]:03X}"))
                elif "Passage_S:" in line:
                    ws = [
                        int(w.strip().lstrip("$"), 16) & 0x3FF
                        for w in lines[idx + 1].split("dw", 1)[1].split(",")
                    ]
                    throats.add(("S", f"{ws[2]:03X}"))
                    throats.add(("S", f"{ws[3]:03X}"))
                elif "Passage_W:" in line:
                    for off in (3, 4):
                        ws = [
                            int(w.strip().lstrip("$"), 16) & 0x3FF
                            for w in lines[idx + off].split("dw", 1)[1].split(",")
                        ]
                        throats.add(("W", f"{ws[3]:03X}"))
                elif "Passage_E:" in line:
                    for off in (3, 4):
                        ws = [
                            int(w.strip().lstrip("$"), 16) & 0x3FF
                            for w in lines[idx + off].split("dw", 1)[1].split(",")
                        ]
                        throats.add(("E", f"{ws[0]:03X}"))
            for direction, ch in sorted(throats):
                val = tt.get(ch)
                if val not in (None, "0x00"):
                    failures.append(
                        f"{kf.name} Passage_{direction} throat ${ch} has tile_type={val} (expected 0x00)"
                    )
        self.assertGreater(checked, 20, "Expected to check >20 DFR1 kits")
        self.assertEqual(failures, [], "\n".join(failures))


if __name__ == "__main__":
    unittest.main()
