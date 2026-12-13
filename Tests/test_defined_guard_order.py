#!/usr/bin/env python3
"""Catch asar defined() guards that are always false where they are read.

Asar reads !defines top-down on every pass, so `if defined("X")` placed before
the file that sets `!X` is always false, and defined() never sees labels.
Both silently drop code. Example: Items/rocs_cape.asm is assembled before
Items/tap_roll.asm, so its TAP_ROLL_DEFINED guard cut the tap-roll art upload
out of the $008A0C Link DMA chain (fixed in a9c8a17c2).
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ENTRY = REPO / "Oracle_main.asm"

INC = re.compile(r'^\s*incsrc\s+"?([^"\s;]+)"?', re.I)
DEF = re.compile(r"^\s*!([A-Za-z_][A-Za-z0-9_]*)\s*(\?=|:=|#=|=)")
CHK = re.compile(r'defined\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*\)')
LABEL = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?::(?!=)|=\s*\$)")

# (name, checking file) -> why it is acceptable that the guard is always false.
LATE_ALLOWED = {
    ("MM_DEKU_CAST_NMI_UPLOAD", "Sprites/NPCs/goron_villager_cast.asm"): "legacy non-arbiter NMI chain (else branch of NMI_ARBITER_DEFINED)",
    ("SEA_ZORA_CAST_NMI_UPLOAD", "Sprites/NPCs/goron_villager_cast.asm"): "legacy non-arbiter NMI chain (else branch of NMI_ARBITER_DEFINED)",
    ("SEA_ZORA_CAST_NMI_UPLOAD", "Sprites/NPCs/mm_deku_cast.asm"): "legacy non-arbiter NMI chain (else branch of NMI_ARBITER_DEFINED)",
    ("NMI_ARBITER_CODE_END_DEFINED", "Overworld/colorsub_lut.asm"): "Bank $68 overlap assert only; check_org_overlap.py covers it",
}
LABEL_ALLOWED = {
    "ExpandedObj_Bank73_End": "bank overlap assert only; check_org_overlap.py covers it",
    "MapleEvent_Bank74End": "bank overlap assert only; check_org_overlap.py covers it",
    "MidframeGuards_Bank69End": "bank overlap assert only; check_org_overlap.py covers it",
    "SkyLoomi_Bank67End": "bank overlap assert only; check_org_overlap.py covers it",
    "WindTribe_Bank67End": "bank overlap assert only; check_org_overlap.py covers it",
    "CatsCuccos4Bpp_Bank73Start": "bank overlap assert only; check_org_overlap.py covers it",
}


def _resolve(cur: Path, rel: str) -> Path | None:
    for base in (cur.parent, REPO):
        p = base / rel
        if p.exists():
            return p.resolve()
    return None


def scan() -> tuple[list[tuple[str, int, str, str]], set[str]]:
    """Return (events in assembly order, label names). Ignores if/else: every include counts."""
    events: list[tuple[str, int, str, str]] = []
    labels: set[str] = set()
    stack: list[Path] = []

    def walk(path: Path) -> None:
        if path in stack or len(stack) > 40:
            return
        stack.append(path)
        rel = str(path.relative_to(REPO)) if path.is_relative_to(REPO) else str(path)
        for i, raw in enumerate(path.read_text(errors="replace").splitlines(), 1):
            line = raw.split(";", 1)[0]
            m = DEF.match(line)
            if m:
                events.append((rel, i, "def", m.group(1)))
            else:
                lm = LABEL.match(line)
                if lm:
                    labels.add(lm.group(1))
            for c in CHK.finditer(line):
                events.append((rel, i, "chk", c.group(1)))
            m = INC.match(line)
            if m:
                tgt = _resolve(path, m.group(1))
                if tgt is not None:
                    walk(tgt)
        stack.pop()

    walk(ENTRY)
    return events, labels


class DefinedGuardOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.events, cls.labels = scan()
        cls.first_def: dict[str, tuple[int, str, int]] = {}
        for idx, (f, line, kind, name) in enumerate(cls.events):
            if kind == "def" and name not in cls.first_def:
                cls.first_def[name] = (idx, f, line)

    def test_walk_reaches_the_build(self) -> None:
        files = {e[0] for e in self.events}
        self.assertIn("Items/tap_roll.asm", files)
        self.assertGreater(len(files), 200)

    def test_no_guard_reads_a_define_set_later_in_another_file(self) -> None:
        bad = []
        for idx, (f, line, kind, name) in enumerate(self.events):
            if kind != "chk" or name not in self.first_def:
                continue
            def_idx, def_file, def_line = self.first_def[name]
            if def_idx > idx and def_file != f and (name, f) not in LATE_ALLOWED:
                bad.append(f"{f}:{line} defined(\"{name}\") is always false; !{name} is first set later at {def_file}:{def_line}")
        self.assertEqual(bad, [], "\n" + "\n".join(bad))

    def test_no_guard_uses_defined_on_a_label(self) -> None:
        bad = sorted({f"{f}:{line} defined(\"{name}\") names a label; defined() only sees !defines"
                      for f, line, kind, name in self.events
                      if kind == "chk" and name in self.labels and name not in self.first_def
                      and name not in LABEL_ALLOWED})
        self.assertEqual(bad, [], "\n" + "\n".join(bad))

    def test_minish_world_bank_overlap_guards_resolve_earlier_defines(self) -> None:
        checks = {name for f, _, kind, name in self.events
                  if f == "Sprites/NPCs/minish_world_npcs.asm" and kind == "chk"}
        for name, expected_def_file in (
            ("COURAGE_GATE_DEFINED", "Overworld/courage_island_gate.asm"),
            ("WAYWARD_TILE_TYPES_BANK68_END_DEFINED", "Overworld/sky_tile_types.asm"),
        ):
            self.assertIn(name, checks)
            self.assertIn(name, self.first_def)
            def_idx, def_file, _ = self.first_def[name]
            self.assertEqual(def_file, expected_def_file)
            chk_indices = [idx for idx, (f, _, kind, n) in enumerate(self.events)
                           if f == "Sprites/NPCs/minish_world_npcs.asm" and kind == "chk" and n == name]
            self.assertLess(def_idx, min(chk_indices))


if __name__ == "__main__":
    unittest.main()
