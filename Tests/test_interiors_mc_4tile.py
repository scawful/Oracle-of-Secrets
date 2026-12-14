#!/usr/bin/env python3
"""Contract tests for Wing 1-4 non-Eon-Abyss Oracle of Secrets MC 4-tile interiors."""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_GEN = ROOT / "Scripts/Generate"
if str(SCRIPTS_GEN) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_GEN))

import gen_wall_profiles as gwp  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402


WING_PROFILES = {
    "hos_timber_a",
    "hos_nexus_020",
    "kalyxo_regional_caves",
    "kalyxo_regional_caves_p02",
    "kalyxo_regional_caves_p0e",
    "kalyxo_caves_ice_slate",
    "frostpeak_caves",
    "frostpeak_caves_p0e",
    "kalyxo_fairy_fountain",
    "graveyard_cavern",
    "lw_houses_timber",
    "lw_ranch_timber",
    "lw_fortune_smith_timber",
    "lw_fortune_teller_timber",
    "zora_jabu_chambers",
    "goron_storage",
    "triforce_sanctuary",
}

# Room $01F (Maple's Home) is shared with Eon Abyss without a world="abyss"
# wall_profiles group, so no Wing kit may claim it.
ABYSS_UNBOUND_ROOMS = {"01F"}
# Dual-world shared Kalyxo/Abyss rooms: each has a world="abyss" override in
# wall_profiles.json (enforced via WallSel_AbyssOnlyRooms when $7EF3CA=$40).
ABYSS_SHARED_LW_KITS = {
    "kalyxo_regional_caves": {"124"},
    "kalyxo_regional_caves_p02": {"114", "11E"},
    "frostpeak_caves_p0e": {"10E"},
    "lw_houses_timber": {"102", "107"},
    "lw_fortune_teller_timber": {"122"},
}


class InteriorsMc4TileTests(unittest.TestCase):
    def test_masked_ramp_and_cave_face_edges(self) -> None:
        from PIL import Image
        import build_kalyxo_caves_mc_kits as caves
        import interiors_mc_common as common

        ramp = [(v, v, v) for v in range(20, 141, 20)]
        swatch = Image.new("RGB", (8, 8))
        mask = (255, 239, 114)
        swatch.putdata(([mask] + ramp) * 8)
        tile = common.crop_patch_grid(swatch, 0, 0, 1, 1, ramp, transparent_colors={mask})
        self.assertEqual(tile[0][0][0], list(range(8)))

        # Distinct tones on each border expose both shifts and any solid padding.
        donor = Image.new("RGB", (304, 96))
        donor.putdata([ramp[(x + y) % 7] for y in range(96) for x in range(304)])
        for x, y, width, height in ((288, 64, 2, 4), (192, 64, 4, 2)):
            wall = caves._crop_cave2(donor, x, y, width, height, ramp)
            for py in range(height * 8):
                for px in range(width * 8):
                    self.assertEqual(wall[py // 8][px // 8][py % 8][px % 8],
                                     (x + px + y + py) % 7 + 1)

    def test_profiles_bound_and_abyss_strictly_isolated(self) -> None:
        wp = json.loads((ROOT / "Dungeons/Data/wall_profiles/wall_profiles.json").read_text(encoding="utf-8"))
        by_name = {p["name"]: p for p in wp["profiles"]}
        self.assertEqual(sorted(p["id"] for p in wp["profiles"]), list(range(1, len(wp["profiles"]) + 1)))
        abyss_groups = [g for g in wp["groups"] if g["name"].startswith("abyss_gbc_")]
        self.assertEqual(len(abyss_groups), 11)
        abyss_permanent_rooms = {
            r.upper() for g in abyss_groups if g.get("world") is None for r in g["rooms"]
        }
        abyss_shared_rooms = {
            r.upper() for g in abyss_groups if g.get("world") == "abyss" for r in g["rooms"]
        }
        self.assertEqual(abyss_shared_rooms, set().union(*ABYSS_SHARED_LW_KITS.values()))

        for pname in WING_PROFILES:
            self.assertIn(pname, by_name, f"Missing profile {pname}")
            p = by_name[pname]
            kname = p["kit"]
            kit = json.loads((ROOT / f"Dungeons/Data/kits/{kname}.kit.json").read_text(encoding="utf-8"))
            self.assertEqual(kit["profile"], pname)
            self.assertIsNone(kit.get("private_row"), f"{kname} must not consume a private_row")
            kit_rooms = {r.upper() for r in kit["rooms"]}
            self.assertEqual(
                kit_rooms & (abyss_permanent_rooms | ABYSS_UNBOUND_ROOMS),
                set(),
                f"{kname} claims permanent/unbound Abyss room",
            )
            self.assertEqual(
                kit_rooms & abyss_shared_rooms,
                ABYSS_SHARED_LW_KITS.get(pname, set()),
                f"{kname} Abyss-shared rooms drifted from dual-world contract",
            )

            words_doc = json.loads((ROOT / f"Dungeons/Data/wall_profiles/{p['words']}").read_text(encoding="utf-8"))
            self.assertIn(words_doc["profile"], {pname, p["words"].removesuffix(".words.json")})
            self.assertTrue(words_doc.get("source_rom_sha256"))
            self.assertTrue(words_doc.get("base_rom_sha256"))
            for key, words in words_doc["classes"].items():
                cid = int(key, 16)
                self.assertIn(cid, gwp.CLASSES)
                self.assertEqual(len(words), gwp.span_words(cid))

        wing_group_names = (WING_PROFILES - {"hos_timber_a"}) | {"hall_of_secrets_timber"}
        for g in wp["groups"]:
            if g["name"] in wing_group_names:
                self.assertIsNone(g.get("world"))
                group_rooms = {r.upper() for r in g["rooms"]}
                self.assertEqual(group_rooms & (abyss_permanent_rooms | ABYSS_UNBOUND_ROOMS), set())
                self.assertEqual(
                    group_rooms & abyss_shared_rooms,
                    ABYSS_SHARED_LW_KITS.get(g["profile"], set()),
                )

    def test_wing_slot_and_slice_budgets(self) -> None:
        # Wing 1: HoS Slot 1 ($01) walls + Bank $45
        hos = json.loads((ROOT / "Dungeons/Data/kits/hos_timber_a.kit.json").read_text(encoding="utf-8"))
        self.assertEqual(hos["sync_style"], "0x87")
        self.assertEqual([s["slot"] for s in hos["sheets"]], [0, 1, 2])
        hos_words = json.loads((ROOT / "Dungeons/Data/wall_profiles/hos_timber_a.words.json").read_text(encoding="utf-8"))
        for o_id, vals in hos_words["classes"].items():
            if o_id in {"001", "002", "060", "061", "100", "101", "102", "103"}:
                for w in vals:
                    ch = int(w.lstrip("$"), 16) & 0x3FF
                    self.assertTrue(0x040 <= ch < 0x080, f"HoS {o_id} word {w} outside Slot 1")

        # Wing 2: Kalyxo $8C fits Bank $64 <= 4119 B; $13D relocation avoids 062/063
        cave = json.loads((ROOT / "Dungeons/Data/kits/kalyxo_regional_caves.kit.json").read_text(encoding="utf-8"))
        lz2_64 = sum((ROOT / f"Dungeons/Data/kits/kalyxo_regional_caves.slot{s}.lz2").stat().st_size for s in (0, 1, 3))
        self.assertLessEqual(lz2_64, 4119)
        cave_words = json.loads((ROOT / "Dungeons/Data/wall_profiles/kalyxo_regional_caves.words.json").read_text(encoding="utf-8"))
        self.assertIn("05D", cave_words["classes"])
        used_chars = {int(w.lstrip("$"), 16) & 0x3FF for vals in cave_words["classes"].values() for w in vals}
        self.assertNotIn(0x062, used_chars)
        self.assertNotIn(0x063, used_chars)

        # Graveyard ($A6) pins Bank $65 slice 0
        grave = json.loads((ROOT / "Dungeons/Data/kits/graveyard_cavern.kit.json").read_text(encoding="utf-8"))
        self.assertEqual(grave["stream_bank"], "0x65")
        self.assertEqual(grave["stream_slice"], 0)

        # Wing 3: LW houses ($A0) strictly Slots 1+2 only, zero Slot 0/3 edits
        lw = json.loads((ROOT / "Dungeons/Data/kits/lw_houses_timber.kit.json").read_text(encoding="utf-8"))
        self.assertEqual([s["slot"] for s in lw["sheets"]], [1, 2])
        # Both streams and the 90-word fortune-teller palette share $669C00..$66A6FF.
        streams = [ROOT / f"Dungeons/Data/kits/lw_houses_timber.slot{s}.lz2" for s in (1, 2)]
        self.assertLessEqual(sum(path.stat().st_size for path in streams) + 90 * 2, 0xB00)
        for ch in lw["in_place"]:
            val = int(ch, 16)
            self.assertTrue(0x040 <= val < 0x0C0, f"lw_houses_timber char {ch} outside Slots 1/2")
        # Ranch ($A1) shares LW Houses Slots 1/2 & D7 Slot 6 via sync_streams, plus its
        # own Slot 5 remap ($23 -> Bank $FE $FEF600..$FEFFFF, shared with room $14D).
        ranch = json.loads((ROOT / "Dungeons/Data/kits/lw_ranch_timber.kit.json").read_text(encoding="utf-8"))
        self.assertEqual(
            [(s["slot"], s["remap_from"], s.get("stream_bank")) for s in ranch["sheets"]],
            [(5, "0x23", "0xFE")],
        )
        self.assertTrue(ranch["sync_streams"])
        fe_streams = [
            ROOT / "Dungeons/Data/kits/lw_ranch_timber.slot5.lz2",
            ROOT / "Dungeons/Data/kits/minish_canopy_house.room14D.slot5.lz2",
        ]
        self.assertLessEqual(sum(path.stat().st_size for path in fe_streams), 0xA00)
        for sib in ("lw_fortune_smith_timber", "lw_fortune_teller_timber"):
            sd = json.loads((ROOT / f"Dungeons/Data/kits/{sib}.kit.json").read_text(encoding="utf-8"))
            self.assertEqual(sd["sheets"], [])
            self.assertTrue(sd["sync_streams"])

        # Wing 4: Bank $65 slice 1 pinned ($A3 + $A5 <= 4096 B), $A4 0-byte sync_streams
        zora = json.loads((ROOT / "Dungeons/Data/kits/zora_jabu_chambers.kit.json").read_text(encoding="utf-8"))
        tri = json.loads((ROOT / "Dungeons/Data/kits/triforce_sanctuary.kit.json").read_text(encoding="utf-8"))
        gor = json.loads((ROOT / "Dungeons/Data/kits/goron_storage.kit.json").read_text(encoding="utf-8"))
        self.assertEqual((zora["stream_bank"], zora["stream_slice"]), ("0x65", 1))
        self.assertEqual((tri["stream_bank"], tri["stream_slice"]), ("0x65", 1))
        slice1_bytes = (
            sum((ROOT / f"Dungeons/Data/kits/zora_jabu_chambers.slot{s}.lz2").stat().st_size for s in (2, 3))
            + (ROOT / "Dungeons/Data/kits/triforce_sanctuary.slot2.lz2").stat().st_size
        )
        self.assertLessEqual(slice1_bytes, 4096)
        self.assertEqual(gor["sheets"], [])
        self.assertTrue(gor["sync_streams"])

    def test_house_openings_keep_the_timber_threshold(self) -> None:
        path = ROOT / "Dungeons/Data/mc_kits/lw_houses_timber/lw_houses_timber_door_frames.json"
        stamps = json.loads(path.read_text())["stamps"]
        for face, row, col, sill in (("N", 2, 2, 0x073), ("S", 0, 2, 0x073)):
            with self.subTest(face=face):
                stamp = stamps[f"LwHouseArt_Passage_{face}"]
                chars = [int(word[1:], 16) & 0x3FF for line in stamp[row:row + 2]
                         for word in line[col:col + 2]]
                self.assertCountEqual(chars, [0x072, 0x072, sill, sill])
        # W/E side doorways: room-side open column is floor ($FFFF), wall-side column is the dark box.
        for face, wall, room in (("W", 2, 3), ("E", 1, 0)):
            with self.subTest(face=face):
                stamp = stamps[f"LwHouseArt_Passage_{face}"]
                self.assertEqual([stamp[r][wall] for r in (2, 3)], ["$0872", "$0872"])
                self.assertEqual([stamp[r][room] for r in (2, 3)], ["$FFFF", "$FFFF"])

    def test_door_patterns_wired_disjoint_and_selector_abyss_guard(self) -> None:
        edf = (ROOT / "Dungeons/estate_door_frames.asm").read_text(encoding="utf-8")
        expected_orgs = {
            "hos_timber_a": "$45B700",
            "graveyard_cavern": "$65AA40",
            "kalyxo_regional_caves": "$66A700",
            "lw_houses_timber": "$66AE00",
            "zora_jabu_chambers": "$66B500",
            "triforce_sanctuary": "$66BB00",
        }
        seen_orgs: set[str] = set()
        for k, org_addr in expected_orgs.items():
            rel = f"Dungeons/Data/mc_kits/{k}/{k}_door_patterns.asm"
            self.assertIn(rel, edf)
            txt = (ROOT / rel).read_text(encoding="utf-8")
            m = re.search(r"^org (\$[0-9A-F]{6})$", txt, re.M)
            self.assertIsNotNone(m)
            self.assertEqual(m.group(1), org_addr)
            self.assertNotIn(org_addr, seen_orgs)
            seen_orgs.add(org_addr)

        sel = (ROOT / "Dungeons/wall_profile_selector.asm").read_text(encoding="utf-8")
        self.assertIn(".check_abyss_sanctuary", sel)
        self.assertIn(".check_abyss_sanctuary_hdr", sel)
        self.assertIn(".abyss_scan", sel)
        self.assertIn(".hdr_abyss_scan", sel)
        self.assertIn("WallSel_AbyssOnlyRooms", sel)
        self.assertIn(".skip_sync_tt", sel)

    def test_yaze_editable_manifest_interiors_present(self) -> None:
        manifest = ysync.load_manifest()
        ids = {a["id"] for a in manifest["assets"]}
        for k in (
            "hos_timber_a",
            "kalyxo_regional_caves",
            "graveyard_cavern",
            "lw_houses_timber",
            "zora_jabu_chambers",
            "triforce_sanctuary",
        ):
            self.assertIn(k, ids)


if __name__ == "__main__":
    unittest.main()
