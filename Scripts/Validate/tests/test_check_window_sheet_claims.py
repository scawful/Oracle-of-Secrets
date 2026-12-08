"""Unit tests for Scripts/Validate/check_window_sheet_claims.py (no ROM needed)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Scripts/Validate"))

import check_window_sheet_claims as cw  # noqa: E402


def inventory(**areas):
    """areas: map id (int) -> (statics list, spriteset ids list)."""
    inv = {"spritesets": {"5": [0x7F - 0x73, 0, 0, 0]}, "overworld_areas": {}, "tail_areas": {}}
    for m in range(0xC0):
        statics, sprites = areas.get(f"m{m:02X}", ([0] * 16, [0, 0, 0]))
        bucket = "overworld_areas" if m < 0xA0 else "tail_areas"
        inv[bucket][str(m)] = {"static_graphics": statics, "sprite_graphics": sprites}
    return inv


SPEC = {"sheets": [
    {"global_sheet": "0xFC", "source": "kit.txt", "worlds": [0, 2]},
    {"global_sheet": "0xF2", "source": "dungeon.txt", "worlds": [3]},
]}


class WindowSheetClaims(unittest.TestCase):
    def run_check(self, inv, claims):
        return cw.check(SPEC, claims, cw.area_loads(inv))

    def test_leak_into_unclaimed_world2_map_fails(self):
        inv = inventory(mB0=([0, 0xFC] + [0] * 14, [0, 0, 0]),
                        m99=([0, 0xFC] + [0] * 14, [0, 0, 0]))
        errors, _ = self.run_check(inv, {"W2 $FC": ["B0"]})
        self.assertEqual(len(errors), 1)
        self.assertIn("$99", errors[0])

    def test_claimed_maps_pass_and_dungeon_world_is_skipped(self):
        inv = inventory(mB0=([0, 0xFC] + [0] * 14, [0, 0, 0]),
                        m36=([0, 0xFC] + [0] * 14, [0, 0, 0]))
        errors, notes = self.run_check(inv, {"W0 $FC": ["36"], "W2 $FC": ["B0"]})
        self.assertEqual(errors, [])
        self.assertTrue(any("W3 $F2" in n and "skipped" in n for n in notes))

    def test_window_worlds_move_a_map_to_world4(self):
        spec = {"sheets": SPEC["sheets"] + [{"global_sheet": "0xFC", "source": "igloo.txt", "worlds": [4]}],
                "window_worlds": [{"map": "0xBE", "world": 4},
                                  {"map": "0x93", "world": 4, "flag": "ENABLE_MINISH_WORLD_CONTENT"},
                                  {"room": "0x104", "world": 4}]}
        inv = inventory(mBE=([0, 0xFC] + [0] * 14, [0, 0, 0]),
                        mB0=([0, 0xFC] + [0] * 14, [0, 0, 0]),
                        m93=([0, 0xFC] + [0] * 14, [0, 0, 0]))
        disabled = cw.disabled_flags(spec, {})
        self.assertEqual(disabled, frozenset({"ENABLE_MINISH_WORLD_CONTENT"}))
        worlds = cw.map_worlds(spec, disabled)
        self.assertEqual(worlds[0xBE], 4)
        self.assertEqual(worlds[0x93], 2)  # flag off: default world
        self.assertEqual(cw.map_worlds(spec)[0x93], 4)
        # $BE now reads the World 4 row, so W2 $FC no longer reaches it.
        errors, notes = cw.check(spec, {"W2 $FC": ["93", "B0"], "W4 $FC": ["BE"]},
                                 cw.area_loads(inv), disabled)
        self.assertEqual(errors, [])
        self.assertTrue(any("room $104 reads world 4" in n for n in notes))
        errors, _ = cw.check(spec, {"W2 $FC": ["93", "B0", "BE"]}, cw.area_loads(inv), disabled)
        self.assertTrue(any("W4 $FC" in e and "no claim" in e and "$BE" in e for e in errors))

    def test_used_row_without_claim_fails(self):
        inv = inventory(m36=([0xFC] + [0] * 15, [0, 0, 0]))
        errors, _ = self.run_check(inv, {})
        self.assertTrue(any("W0 $FC" in e and "no claim" in e for e in errors))

    def test_spriteset_sheets_count_as_loads(self):
        # spriteset 5 holds sprite sheet $7F-$73 -> global $7F; use a window id instead
        inv = inventory(m90=([0] * 16, [5, 0, 0]))
        inv["spritesets"]["5"] = [0xFC - 0x73, 0, 0, 0]
        errors, _ = self.run_check(inv, {"W2 $FC": ["B0"]})
        self.assertTrue(any("$90" in e for e in errors))

    def test_partial_area_data_refused(self):
        inv = inventory()
        del inv["tail_areas"]
        errors, _ = self.run_check(inv, {})
        self.assertTrue(any("refusing a partial check" in e for e in errors))

    def test_claim_without_entry_fails(self):
        errors, _ = self.run_check(inventory(), {"W2 $E8": ["B0"]})
        self.assertTrue(any("W2 $E8" in e and "no json entry" in e for e in errors))

    def test_repo_claims_cover_repo_spec_keys(self):
        spec = json.loads(cw.SPEC.read_text())
        claims = json.loads(cw.CLAIMS.read_text())["claims"]
        keys = {cw.claim_key(w, s) for w, s in cw.window_rows(spec)}
        self.assertEqual(set(claims) - keys, set())

    def test_flag_off_row_is_skipped_and_flag_on_row_is_checked(self):
        spec = {"sheets": [{"global_sheet": "0xFA", "source": "minish.txt", "worlds": [2],
                            "flag": "ENABLE_MINISH_WORLD_CONTENT"}]}
        inv = inventory(mAD=([0, 0xFA] + [0] * 14, [0, 0, 0]))
        loads = cw.area_loads(inv)
        off = cw.disabled_flags(spec, {"ENABLE_MINISH_WORLD_CONTENT": 0})
        errors, notes = cw.check(spec, {}, loads, off)
        self.assertEqual(errors, [])
        self.assertTrue(any("ENABLE_MINISH_WORLD_CONTENT is off" in n for n in notes))
        on = cw.disabled_flags(spec, {"ENABLE_MINISH_WORLD_CONTENT": 1})
        errors, _ = cw.check(spec, {}, loads, on)
        self.assertTrue(any("W2 $FA" in e and "$AD" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
