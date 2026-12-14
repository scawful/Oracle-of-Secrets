"""Unit & regression tests for Scripts/Rooms/spriteset_planner.py.

Requires NO external ROM file: uses SyntheticRomBuilder from
Scripts/Build/tests/test_sprite_sheet_compat.py and synthetic blockset tables
matching Oracle of Secrets' real SpriteBlockset rows.
"""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

THIS_DIR = Path(__file__).resolve().parent
PLANNER_DIR = THIS_DIR.parent


def _resolve_repo_root() -> Path:
    # Works both inside `Scripts/Rooms/tests/` and staged under `<scratch>/files/Scripts/Rooms/tests/`
    cand = THIS_DIR.parents[2]
    if (cand / "Data" / "qa" / "sprite_requirements.json").is_file():
        return cand
    fallback = Path("/Users/scawful/src/hobby/oracle-of-secrets")
    if (fallback / "Data" / "qa" / "sprite_requirements.json").is_file():
        return fallback
    raise RuntimeError(f"Cannot locate Oracle of Secrets repo root from {THIS_DIR}")


REPO_ROOT = _resolve_repo_root()
for _p in (
    PLANNER_DIR,
    REPO_ROOT / "Scripts" / "Build",
    REPO_ROOT / "Scripts" / "Build" / "tests",
    REPO_ROOT / "Scripts" / "Tools",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import check_sprite_sheet_compat as cssc  # noqa: E402
import spriteset_planner as sp  # noqa: E402
from test_sprite_sheet_compat import SyntheticRomBuilder  # noqa: E402


def _build_five_real_rooms_rom() -> SyntheticRomBuilder:
    """Build a synthetic 4MB LoROM reproducing the exact headers, blocksets, and sprites of 5 real rooms."""
    b = SyntheticRomBuilder(enable_oosr=True, enable_oosg=True)

    # Clear default UW rows 0x40..0x8F, then populate representative real rows from oos168x.sfc / gfx_sheet_inventory.json
    for bid in range(0x40, 0x90):
        b.set_spriteset(bid, [0, 0, 0, 0])

    # Real UW blocksets from oos168x.sfc:
    b.set_spriteset(0x48, [0x92, 0x82, 0xA1, 0xC5])  # ss=0x08
    b.set_spriteset(0x49, [0x92, 0x91, 0xA1, 0xC5])  # ss=0x09
    b.set_spriteset(0x4A, [0xA2, 0x82, 0xA1, 0xC5])  # ss=0x0A (AntiKirby override in 0x00A8/0x00A9)
    b.set_spriteset(0x4B, [0xA2, 0x82, 0xA1, 0xA4])  # ss=0x0B
    b.set_spriteset(0x51, [0x92, 0x93, 0x95, 0xC6])  # ss=0x11 (Room 0x0035)
    b.set_spriteset(0x53, [0x92, 0x91, 0xA1, 0xC5])  # ss=0x13 (Room 0x000A)
    b.set_spriteset(0x59, [0x92, 0x93, 0x9A, 0xC5])  # ss=0x19 (Rooms 0x008E / 0x008F)
    b.set_spriteset(0x5A, [0x92, 0x82, 0xA7, 0xC5])  # ss=0x1A
    b.set_spriteset(0x5E, [0x92, 0x93, 0x9A, 0xC5])  # ss=0x1E
    b.set_spriteset(0x65, [0x92, 0x91, 0x9A, 0xC5])  # ss=0x25
    b.set_spriteset(0x66, [0x92, 0x93, 0x9A, 0xC6])  # ss=0x26
    b.set_spriteset(0x6C, [0x92, 0x91, 0x95, 0xC5])  # ss=0x2C
    b.set_spriteset(0x75, [0xB0, 0x82, 0x98, 0xC5])  # ss=0x35 (Room 0x0017)
    b.set_spriteset(0x7B, [0xB0, 0xF7, 0xF8, 0xB5])  # ss=0x3B (Room 0x00F7 Wind Tribe 1F)
    b.set_spriteset(0x7C, [0xB0, 0xF7, 0xF8, 0xB5])  # ss=0x3C (Wind Tribe 2F)

    # 1. Room 0x000A (D1 Mushroom Grotto): ss=0x13, HelmetChuchu (0x05) + Puffstool (0xB1)
    b.set_room(0x000A, 0x13, [(6, 7, 0x05), (9, 8, 0xB1)])
    # 2. Room 0x0017 (Wolfos miniboss): ss=0x35, Wolfos (0xA9) + CrystalSwitch (0x1E) + Goriya (0x2C)
    b.set_room(0x0017, 0x35, [(11, 14, 0xA9), (22, 13, 0x1E), (9, 24, 0x2C)])
    # 3. Room 0x0035 (Water room): ss=0x11, CheepCheep (0xAB) + CrystalSwitch (0x1E) + SeaUrchin (0xAE)
    b.set_room(0x0035, 0x11, [(10, 10, 0xAB), (24, 24, 0x1E), (20, 8, 0xAE)])
    # 4. Room 0x008F (Rollers + DekuLeaf): ss=0x19, Roller_Down (0x5D) + Roller_Right (0x5F) + DekuLeaf (0x77)
    b.set_room(0x008F, 0x19, [(7, 20, 0x5D), (20, 20, 0x5F), (4, 4, 0x77)])
    #    Contrast Room 0x008E (Rollers + DekuBaba 0x86): tile overlap on Slot 2!
    b.set_room(0x008E, 0x19, [(7, 20, 0x5D), (20, 20, 0x5F), (24, 4, 0x86)])
    # 5. Room 0x00F7 (Wind Tribe 1F Sanctuary): ss=0x3B, SkyLoomi (0x2F) + SkyWindTribe (0x3E)
    b.set_room(0x00F7, 0x3B, [(8, 8, 0x2F), (9, 10, 0x3E)])

    return b


class TestSpritesetPlannerRealRooms(unittest.TestCase):
    """Verifies planner output against 5 real Oracle of Secrets rooms."""

    def setUp(self) -> None:
        self.rom_builder = _build_five_real_rooms_rom()
        self.rom_bytes = bytes(self.rom_builder.rom)

    def test_real_room_1_000a_helmet_chuchu_and_puffstool_host_found(self) -> None:
        # 0x05 HelmetChuchu (Slot 0: 0xB0/0xB1) + 0xB1 Puffstool (dynamic_vram Slot 3 $C0-$DF).
        plan = sp.plan_spritesets(
            [],
            room_id=0x000A,
            rom=self.rom_bytes,
            root=REPO_ROOT,
        )
        self.assertEqual(plan["status"], "HOST_FOUND")
        self.assertFalse(plan["context"]["current_compatible"])
        self.assertTrue(plan["intrinsic_analysis"]["intrinsically_compatible"])
        self.assertEqual(plan["intrinsic_analysis"]["smallest_intrinsic_conflicts"], [])
        self.assertEqual(
            plan["intrinsic_analysis"]["required_slot_sheets"]["slot_0"],
            ["0xB0", "0xB1"],
        )
        self.assertEqual(plan["intrinsic_analysis"]["required_slot_sheets"]["slot_3"], "<any>")
        req_b1 = next(r for r in plan["requested_sprites"] if r["id"] == "0xB1")
        self.assertEqual(req_b1["kind"], "dynamic_vram")
        self.assertEqual(req_b1["vram_slots"], [3])
        self.assertEqual(req_b1["sub_slot_tiles"], 32)
        compat_ids = [h["spriteset_id"] for h in plan["compatible_spritesets"]]
        self.assertIn("0x35", compat_ids)

    def test_catalog_gap_orthogonal_static_slots_unbacked(self) -> None:
        # 0x05 HelmetChuchu (Slot 0: 0xB0/0xB1) + 0xB2 WindmillGuy (Slot 3: 0xAB)
        # Orthogonal static slots -> 0 intrinsic conflicts, no dungeon spriteset loads both.
        plan = sp.plan_spritesets(
            ["0x05", "0xB2"],
            scope="dungeon",
            rom=self.rom_bytes,
            root=REPO_ROOT,
        )
        self.assertEqual(plan["status"], "CATALOG_GAP")
        self.assertEqual(plan["compatible_spritesets"], [])
        self.assertTrue(plan["intrinsic_analysis"]["intrinsically_compatible"])
        self.assertEqual(plan["intrinsic_analysis"]["smallest_intrinsic_conflicts"], [])
        self.assertEqual(
            plan["intrinsic_analysis"]["required_slot_sheets"]["slot_0"],
            ["0xB0", "0xB1"],
        )
        self.assertEqual(
            plan["intrinsic_analysis"]["required_slot_sheets"]["slot_3"],
            ["0xAB"],
        )
        closest_ids = [c["spriteset_id"] for c in plan["closest_existing_spritesets"]]
        self.assertIn("0x35", closest_ids)

    def test_real_room_2_0017_wolfos_crystal_switch_goriya_slot3_conflict(self) -> None:
        # 0xA9 Wolfos (dynamic full_slots [2, 3]) + 0x1E CrystalSwitch (Slot 3) + 0x2C Goriya (Slot 3)
        plan = sp.plan_spritesets(
            [],
            room_id=0x0017,
            rom=self.rom_bytes,
            root=REPO_ROOT,
        )
        self.assertEqual(plan["status"], "INTRINSIC_CONFLICT")
        self.assertEqual(plan["compatible_spritesets"], [])
        confs = plan["intrinsic_analysis"]["smallest_intrinsic_conflicts"]
        self.assertGreaterEqual(len(confs), 3)
        slots = {c["slot"] for c in confs}
        self.assertEqual(slots, {3})
        pairs = {frozenset((c["sprite_a"], c["sprite_b"])) for c in confs}
        self.assertIn(frozenset(("0x1E", "0x2C")), pairs)
        self.assertIn(frozenset(("0xA9", "0x1E")), pairs)
        self.assertIn(frozenset(("0xA9", "0x2C")), pairs)

    def test_real_room_3_0035_d4_sea_urchin_nmi_and_crystal_switch_carving_host_found(self) -> None:
        # Commit 0ea4f28c8 resolved Room 0x0035's Slot 3 conflict in D4 Zora Temple:
        #   - 0xAE SeaUrchin_D4 streams Sheet 0x8C into Slot 3 $CC-$CF/$DC-$DF (dynamic_vram in 0x34/0x35)
        #   - 0x1E CrystalSwitch uses specific_tiles 0xE4/0xE5/0xF4/0xF5 on Slot 3 (sheet 0xC6)
        #   - 0xAB CheepCheep_Blooper writes disjoint NMI tiles 0xC8..0xCB/0xD8..0xDB/0xE8..0xEB/0xF8..0xFB
        plan = sp.plan_spritesets(
            [],
            room_id=0x0035,
            rom=self.rom_bytes,
            root=REPO_ROOT,
        )
        self.assertEqual(plan["status"], "HOST_FOUND")
        self.assertTrue(plan["context"]["current_compatible"])
        self.assertTrue(plan["intrinsic_analysis"]["intrinsically_compatible"])
        self.assertEqual(plan["intrinsic_analysis"]["smallest_intrinsic_conflicts"], [])
        cur_host = next(h for h in plan["compatible_spritesets"] if h["spriteset_id"] == "0x11")
        self.assertTrue(cur_host["is_current_context_spriteset"])
        by_sid = {a["sprite_id"]: a for a in cur_host["assignments"]}
        self.assertEqual(by_sid["0xAE"]["kind"], "dynamic_vram")
        self.assertEqual(by_sid["0xAE"]["vram_slots"], [3])
        self.assertEqual(by_sid["0xAE"]["sub_slot_tiles_count"], 8)
        self.assertEqual(by_sid["0x1E"]["slot"], 3)
        self.assertEqual(by_sid["0x1E"]["sheet"], "0xC6")
        self.assertEqual(by_sid["0xAB"]["vram_slots"], [3])
        self.assertEqual(len(cur_host["tile_carvings"]), 2)
        carved = {
            (c["slot"], c["static_sprite"], c["dynamic_writer"], c["dynamic_tiles_count"])
            for c in cur_host["tile_carvings"]
        }
        self.assertEqual(
            carved,
            {
                (3, "0x1E (CrystalSwitch)", "0xAB (CheepCheep_Blooper)", 16),
                (3, "0x1E (CrystalSwitch)", "0xAE (SeaUrchin_D4)", 8),
            },
        )
        req_ae = next(r for r in plan["requested_sprites"] if r["id"] == "0xAE")
        self.assertEqual(req_ae["kind"], "dynamic_vram")
        self.assertEqual(req_ae["vram_slots"], [3])
        self.assertEqual(req_ae["sub_slot_tiles"], 8)

    def test_d4_sea_urchin_dynamic_vram_catches_slot3_conflicts_and_allows_disjoint_controls(self) -> None:
        # L446/L472: 0xAE SeaUrchin_D4's Slot 3 $CC-$CF/$DC-$DF tiles are visible to the planner in 0x34/0x35.
        blocksets = {
            0x51: [0x92, 0x93, 0x95, 0xC6],
            0x52: [0x92, 0x93, 0x95, 0xAB],  # Goriya 0x2C Slot 3 sheet
            0x53: [0x92, 0x93, 0x95, 0xB5],  # KydrogNPC 0x7B Slot 3 sheet
        }
        expected_overlap = ["0xCC", "0xCD", "0xCE", "0xCF", "0xDC", "0xDD", "0xDE", "0xDF"]

        # Failing example 1: overlapping dynamic Slot 3 writer 0x9C PigMoblin in room 0x0035
        dyn_clash = sp.plan_spritesets(
            "0xAE, 0x9C",
            room_id=0x0035,
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertEqual(dyn_clash["status"], "INTRINSIC_CONFLICT")
        self.assertEqual(dyn_clash["compatible_spritesets"], [])
        c_dyn = dyn_clash["intrinsic_analysis"]["smallest_intrinsic_conflicts"][0]
        self.assertEqual(c_dyn["kind"], "dynamic_vs_dynamic")
        self.assertEqual(c_dyn["slot"], 3)
        self.assertEqual(c_dyn["overlapping_tiles"], expected_overlap)

        # Failing example 2: uncarved static Slot 3 sprite 0x2C Goriya in room 0x0034
        static_clash = sp.plan_spritesets(
            "0xAE, 0x2C",
            room_id=0x0034,
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertEqual(static_clash["status"], "INTRINSIC_CONFLICT")
        self.assertEqual(static_clash["compatible_spritesets"], [])
        c_static = static_clash["intrinsic_analysis"]["smallest_intrinsic_conflicts"][0]
        self.assertEqual(c_static["kind"], "dynamic_vs_static")
        self.assertEqual(c_static["slot"], 3)
        self.assertEqual(c_static["sprite_a"], "0xAE")
        self.assertEqual(c_static["sprite_b"], "0x2C")

        # Failing example 3: tile-carved static Slot 3 sprite 0x7B KydrogNPC overlapping $CC-$CF/$DC-$DF
        tile_clash = sp.plan_spritesets(
            "0xAE, 0x7B",
            room_id=0x0035,
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertEqual(tile_clash["status"], "INTRINSIC_CONFLICT")
        c_tile = tile_clash["intrinsic_analysis"]["smallest_intrinsic_conflicts"][0]
        self.assertEqual(c_tile["kind"], "dynamic_vs_static")
        self.assertEqual(c_tile["slot"], 3)
        self.assertEqual(c_tile["overlapping_tiles"], expected_overlap)

        # Control: disjoint Slot 3 NMI writer 0xB4 NightPoe ($EC-$EF/$FC-$FF) still coexists cleanly
        disjoint_ctrl = sp.plan_spritesets(
            "0xAE, 0xB4",
            room_id=0x0035,
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertEqual(disjoint_ctrl["status"], "HOST_FOUND")
        self.assertTrue(disjoint_ctrl["intrinsic_analysis"]["intrinsically_compatible"])

    def test_slot3_conflict_preserved_outside_d4_sea_urchin_override(self) -> None:
        # Control: the exact same trio (0xAB + 0x1E + 0xAE) in a non-D4 synthetic room (0x0010,
        # outside 0x34/0x35) still hits INTRINSIC_CONFLICT on Slot 3:
        #   - static_vs_static: 0x1E ({0xA4, 0xAE, 0xC5, 0xC6}) vs 0xAE ({0x84, 0x8C, 0xB7, 0xC9})
        #   - dynamic_vs_static: 0xAB (16 NMI tiles on Slot 3) vs 0xAE (uncarved Slot 3 OAM rules)
        # 0xAB vs 0x1E does not conflict because 0x1E's specific_tiles are disjoint from 0xAB.
        b = _build_five_real_rooms_rom()
        b.set_room(0x0010, 0x11, [(10, 10, 0xAB), (24, 24, 0x1E), (20, 8, 0xAE)])
        plan = sp.plan_spritesets(
            [],
            room_id=0x0010,
            rom=bytes(b.rom),
            root=REPO_ROOT,
        )
        self.assertEqual(plan["status"], "INTRINSIC_CONFLICT")
        self.assertEqual(plan["compatible_spritesets"], [])
        self.assertFalse(plan["context"]["current_compatible"])
        confs = plan["intrinsic_analysis"]["smallest_intrinsic_conflicts"]
        pairs = {(c["kind"], frozenset((c["sprite_a"], c["sprite_b"])), c["slot"]) for c in confs}
        self.assertIn(("static_vs_static", frozenset(("0x1E", "0xAE")), 3), pairs)
        self.assertIn(("dynamic_vs_static", frozenset(("0xAB", "0xAE")), 3), pairs)
        self.assertNotIn(("dynamic_vs_static", frozenset(("0xAB", "0x1E")), 3), pairs)

    def test_real_room_4_008f_rollers_coexist_with_deku_leaf_vs_008e_deku_baba_clash(self) -> None:
        # Room 0x008F: 0x5D Roller_Down + 0x5F Roller_Right + 0x77 DekuLeaf -> disjoint Slot 2 tiles!
        plan_ok = sp.plan_spritesets(
            [],
            room_id=0x008F,
            rom=self.rom_bytes,
            root=REPO_ROOT,
        )
        self.assertEqual(plan_ok["status"], "HOST_FOUND")
        self.assertTrue(plan_ok["context"]["current_compatible"])
        host_ss = [h["spriteset_id"] for h in plan_ok["compatible_spritesets"]]
        # All dungeon blocksets with 0x95 or 0x9A in Slot 2 host this trio cleanly:
        for expected_ss in ("0x11", "0x19", "0x1E", "0x25", "0x26", "0x2C"):
            self.assertIn(expected_ss, host_ss)
        cur_host = next(h for h in plan_ok["compatible_spritesets"] if h["spriteset_id"] == "0x19")
        self.assertTrue(cur_host["is_current_context_spriteset"])
        self.assertEqual(len(cur_host["tile_carvings"]), 2)

        # Contrast Room 0x008E: 0x5D + 0x5F + 0x86 DekuBaba -> overlapping Slot 2 tiles!
        plan_bad = sp.plan_spritesets(
            [],
            room_id=0x008E,
            rom=self.rom_bytes,
            root=REPO_ROOT,
        )
        self.assertEqual(plan_bad["status"], "INTRINSIC_CONFLICT")
        self.assertEqual(plan_bad["compatible_spritesets"], [])
        confs = plan_bad["intrinsic_analysis"]["smallest_intrinsic_conflicts"]
        by_victim = {c["sprite_b"]: c["overlapping_tiles"] for c in confs}
        self.assertEqual(by_victim["0x5D"], ["0x88", "0x89", "0x8A", "0x98", "0x99", "0x9A"])
        self.assertEqual(by_victim["0x5F"], ["0x8E", "0x8F", "0x9E", "0x9F"])

    def test_real_room_5_00f7_wind_tribe_sanctuary_loomi_wind_tribe_and_night_poe(self) -> None:
        # Room 0x00F7: 0x2F SkyLoomi (Slot 1: 0xF7) + 0x3E SkyWindTribe (Slot 2: 0xF8) + 0xB4 NightPoe (dynamic Slot 3)
        plan = sp.plan_spritesets(
            "0xB4",
            room_id=0x00F7,
            include_placed=True,
            rom=self.rom_bytes,
            root=REPO_ROOT,
        )
        self.assertEqual(plan["status"], "HOST_FOUND")
        self.assertTrue(plan["context"]["current_compatible"])
        host_ss = [h["spriteset_id"] for h in plan["compatible_spritesets"]]
        self.assertEqual(host_ss, ["0x3B", "0x3C"])


class TestSpritesetPlannerSolverAndBreakIt(unittest.TestCase):
    """Covers alt_slot routing, room/map hooks, dynamic-vs-dynamic clashes, and break-it cases."""

    def test_alt_slot_avoids_primary_slot_conflict(self) -> None:
        # 0x61 Beamos: primary Slot 2 {0x85, 0xA1}, alt_slot Slot 0 {0x92, 0xA2}
        # 0x6F Keese: Slot 2 {0x8F, 0x9A} (disjoint from Beamos primary Slot 2!)
        # Blockset 0x59 [0x92, 0x93, 0x9A, 0xC5] satisfies Keese in Slot 2 (0x9A) and Beamos via alt_slot Slot 0 (0x92).
        blocksets = {
            0x48: [0x92, 0x82, 0xA1, 0xC5],  # Slot 2 = 0xA1 (misses Keese)
            0x59: [0x92, 0x93, 0x9A, 0xC5],  # Slot 0 = 0x92 (Beamos alt), Slot 2 = 0x9A (Keese)
        }
        plan = sp.plan_spritesets(
            "Beamos, Keese",
            scope="dungeon",
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertEqual(plan["status"], "HOST_FOUND")
        self.assertEqual([h["spriteset_id"] for h in plan["compatible_spritesets"]], ["0x19"])
        beamos_asg = next(
            a for a in plan["compatible_spritesets"][0]["assignments"] if a["sprite_id"] == "0x61"
        )
        self.assertEqual(beamos_asg["slot"], 0)
        self.assertEqual(beamos_asg["sheet"], "0x92")
        self.assertTrue(beamos_asg["used_alt_slot"])

    def test_context_load_time_override_room_00a8_anti_kirby(self) -> None:
        # Blockset 0x4A is [0xA2, 0x82, 0xA1, 0xC5].
        # In Room 0x00A8 ONLY, load-time hook swaps Slot 3 0xC5 -> 0xB2 for 0xA8 AntiKirby,
        # preserving Slot 0 0xA2 for 0x67 WallCannon_VRight.
        blocksets = {0x4A: [0xA2, 0x82, 0xA1, 0xC5]}
        without_room = sp.plan_spritesets(
            "0xA8, 0x67",
            scope="dungeon",
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertNotEqual(without_room["status"], "HOST_FOUND")
        self.assertEqual(without_room["compatible_spritesets"], [])

        in_room_00a8 = sp.plan_spritesets(
            "0xA8, 0x67",
            room_id=0x00A8,
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertEqual(in_room_00a8["status"], "HOST_FOUND")
        self.assertEqual([h["spriteset_id"] for h in in_room_00a8["compatible_spritesets"]], ["0x0A"])
        self.assertEqual(
            in_room_00a8["compatible_spritesets"][0]["effective_sheets"],
            ["0xA2", "0x82", "0xA1", "0xB2"],
        )

    def test_shrine_power_darknut_override_and_control(self) -> None:
        blocksets = {0x5E: [0x92, 0x93, 0x9A, 0xC5]}
        # Rooms 0x0075, 0x0084, and 0x0085 with spriteset 0x1E (effective 0x5E) host
        # Darknut + PigMoblin cleanly via ShrinePowerDarknut_OverlayBuffer/Vram.
        for rid, cast in ((0x0084, "0x1D, 0x9C, 0x91"), (0x0085, "0x1D, 0x9C")):
            res = sp.plan_spritesets(
                cast,
                room_id=rid,
                blocksets=blocksets,
                root=REPO_ROOT,
            )
            self.assertEqual(res["status"], "HOST_FOUND")
            self.assertEqual([h["spriteset_id"] for h in res["compatible_spritesets"]], ["0x1E"])
        # Unfixed Shrine of Power sibling 0x0073 still rejects 0x5E (no runtime overlay).
        in_0073 = sp.plan_spritesets(
            "0x1D, 0x9C",
            room_id=0x0073,
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertNotEqual(in_0073["status"], "HOST_FOUND")
        self.assertEqual(in_0073["compatible_spritesets"], [])
        # Break-it: CrystalSwitch (0x1E) collides on Slot 3 tiles E4/E5/F4/F5 with Darknut_ShrinePower.
        clash_0075 = sp.plan_spritesets(
            "0x1D, 0x1E",
            room_id=0x0075,
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertNotEqual(clash_0075["status"], "HOST_FOUND")
        self.assertEqual(clash_0075["compatible_spritesets"], [])

    def test_dynamic_vs_dynamic_disjoint_vs_overlapping_and_boss_dma(self) -> None:
        blocksets = {0x51: [0x92, 0x93, 0x95, 0xC6]}

        # 1. Disjoint sub-slot NMI pair on Slot 3: 0xAB CheepCheep (C8..FB) + 0xB4 NightPoe (EC..FF) -> OK!
        disjoint = sp.plan_spritesets(
            "0xAB, 0xB4",
            scope="dungeon",
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertEqual(disjoint["status"], "HOST_FOUND")

        # 2. Overlapping sub-slot NMI pair on Slot 2: 0x2E GlaciaWitches (A0..A7,B0..B7) + 0x77 DekuLeaf (80..83,90..93,A0..A3,B0..B3)
        overlapping_nmi = sp.plan_spritesets(
            "0x2E, 0x77",
            scope="dungeon",
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertEqual(overlapping_nmi["status"], "INTRINSIC_CONFLICT")
        conf = overlapping_nmi["intrinsic_analysis"]["smallest_intrinsic_conflicts"][0]
        self.assertEqual(conf["kind"], "dynamic_vs_dynamic")
        self.assertEqual(conf["slot"], 2)
        self.assertEqual(
            conf["overlapping_tiles"],
            ["0xA0", "0xA1", "0xA2", "0xA3", "0xB0", "0xB1", "0xB2", "0xB3"],
        )

        # 3. Full-slot NMI streamers on Slot 1: 0x30 WaywardVillager + 0x47 TorchFreezeSlug -> conflict on Slot 1!
        full_nmi = sp.plan_spritesets(
            "0x30, 0x47",
            scope="dungeon",
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertEqual(full_nmi["status"], "INTRINSIC_CONFLICT")
        self.assertEqual(full_nmi["intrinsic_analysis"]["smallest_intrinsic_conflicts"][0]["slot"], 1)

        # 4. Boss DMA uploader 0x7A Kydreeok (Slots 0, 1) + static Slot 0 Stalfos 0xA7 -> conflict on Slot 0!
        boss_clash = sp.plan_spritesets(
            "0x7A, 0xA7",
            scope="dungeon",
            blocksets=blocksets,
            root=REPO_ROOT,
        )
        self.assertEqual(boss_clash["status"], "INTRINSIC_CONFLICT")
        self.assertEqual(boss_clash["intrinsic_analysis"]["smallest_intrinsic_conflicts"][0]["slot"], 0)

    def test_ow_area_runtime_hooks_eon_owl_and_sea_zora_cast(self) -> None:
        # OW $40 + spr_gfx=0x18 [0x89, 0xCA, 0xAA, 0xA9]: EonOwl_ArrivalSheet swaps Slot 0 -> 0xB5,
        # clobbering EonScrub (0x14, which needs Slot 0 = 0x89 on OW $40-$7F).
        ow_blocksets = {0x18: [0x89, 0xCA, 0xAA, 0xA9]}
        owl_scrub = sp.plan_spritesets(
            "0x0A, 0x14",
            map_id=0x40,
            blocksets=ow_blocksets,
            root=REPO_ROOT,
        )
        self.assertNotEqual(owl_scrub["status"], "HOST_FOUND")
        self.assertEqual(owl_scrub["compatible_spritesets"], [])

        # OW $A6 (SeaZoraCast active area): 0xB8 streams custom 4bpp into Slot 1 ($5400-$57FF),
        # so co-placing a Slot 1 static sprite (e.g. 0x41 BlueSoldier needing Slot 1 0xBC) conflicts on Slot 1!
        szc_blocksets = {0x04: [0xBB, 0xBC, 0x7F, 0x84]}
        szc_clash = sp.plan_spritesets(
            "0xB8, 0x41",
            map_id=0xA6,
            blocksets=szc_blocksets,
            root=REPO_ROOT,
        )
        self.assertEqual(szc_clash["status"], "INTRINSIC_CONFLICT")
        self.assertEqual(szc_clash["intrinsic_analysis"]["smallest_intrinsic_conflicts"][0]["slot"], 1)

    def test_break_it_invalid_2bpp_and_wrong_world_oosg_sheets_rejected(self) -> None:
        # Break-it 1: 2bpp sheet 0x71 in Slot 1 must disqualify the blockset even if Slot 0 matches 0xA7 Stalfos (0x92).
        bad_2bpp = {0x41: [0x92, 0x71, 0xA1, 0xC5]}
        p1 = sp.plan_spritesets("0xA7", scope="dungeon", blocksets=bad_2bpp, root=REPO_ROOT)
        self.assertEqual(p1["compatible_spritesets"], [])

        # Break-it 2: Custom 3bpp OOSG sheet 0xF7 (SkyLoomi) is valid in Special OW (world 2, map 0x80)
        # and Dungeon (world 3), NOT Light World OW (world 0, map 0x00).
        loomi_ow_sets = {0x20: [0xB0, 0xF7, 0xF8, 0xB5]}
        lw_plan = sp.plan_spritesets("0x2F", map_id=0x00, blocksets=loomi_ow_sets, root=REPO_ROOT)
        self.assertEqual(lw_plan["compatible_spritesets"], [])

        sw_plan = sp.plan_spritesets("0x2F", map_id=0x80, blocksets=loomi_ow_sets, root=REPO_ROOT)
        self.assertEqual([h["spriteset_id"] for h in sw_plan["compatible_spritesets"]], ["0x20"])

    def test_break_it_overlord_ids_and_custom_requirements_isolation(self) -> None:
        # Overlord IDs ($F3-$FF) must raise a clean ValueError instead of silently passing as unmapped/page0.
        with self.assertRaises(ValueError):
            sp.parse_sprite_tokens("0xF4", root=REPO_ROOT)

        # Custom --requirements override must restore global cssc tables cleanly on exit.
        orig_name = cssc.SPRITE_REQUIREMENTS_BY_ID[0x05]["name"]
        custom_doc = json.loads((REPO_ROOT / "Data" / "qa" / "sprite_requirements.json").read_text(encoding="utf-8"))
        for entry in custom_doc["sprites"]:
            if entry["id"] == "0x05":
                entry["name"] = "TempTestChuchu"
                break

        with tempfile.TemporaryDirectory() as td:
            req_path = Path(td) / "req.json"
            inv_path = Path(td) / "inv.json"
            out_path = Path(td) / "plan.json"
            req_path.write_text(json.dumps(custom_doc), encoding="utf-8")
            inv_path.write_text(
                json.dumps({"spritesets": {"117": [0xB0 - 0x73, 0x82 - 0x73, 0x98 - 0x73, 0xC5 - 0x73]}}),
                encoding="utf-8",
            )
            buf_out = io.StringIO()
            with redirect_stdout(buf_out):
                rc = sp.main([
                    "--sprites", "TempTestChuchu",
                    "--blocksets-json", str(inv_path),
                    "--requirements", str(req_path),
                    "--out-json", str(out_path),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            emitted = json.loads(buf_out.getvalue())
            self.assertEqual(emitted["schema"], sp.SPRITESET_PLAN_SCHEMA)
            self.assertEqual(emitted["status"], "HOST_FOUND")
            self.assertEqual(emitted["requested_sprites"][0]["name"], "TempTestChuchu")
            self.assertTrue(out_path.is_file())

        # Global state restored!
        self.assertEqual(cssc.SPRITE_REQUIREMENTS_BY_ID[0x05]["name"], orig_name)

        # --strict returns exit code 1 when no host exists, exit code 2 on invalid input
        with tempfile.TemporaryDirectory() as td:
            inv_path = Path(td) / "inv.json"
            inv_path.write_text(json.dumps({"spritesets": {"81": [0x92, 0x93, 0x95, 0xC6]}}), encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                rc_strict = sp.main([
                    "--sprites", "0x1E,0x2C",
                    "--blocksets-json", str(inv_path),
                    "--strict",
                ])
            self.assertEqual(rc_strict, 1)

            with redirect_stderr(io.StringIO()):
                rc_err = sp.main(["--sprites", "0xFF", "--blocksets-json", str(inv_path)])
            self.assertEqual(rc_err, 2)


if __name__ == "__main__":
    unittest.main()
