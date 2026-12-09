"""save_audit.py and stop_saves.py against a small synthetic item map (no ROM, no emulator)."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import save_audit  # noqa: E402
import stop_saves as ss  # noqa: E402

BEATS = ["B01_INTRO", "B02_D1", "B03_POST_D1", "B04_D2", "B05_D3", "B06_HARBOR_S1", "B07_D4",
         "B08_MID_EXPLORE", "B09_S2_D6", "B10_D7", "B11_GARRISON_S3", "B12_SKY_D8", "B13_FORTRESS_FINALE"]


def tracker():
    def item(i, beat, sram, kind="required", loc="somewhere"):
        return {"id": i, "name": i.title(), "beat": beat, "kind": kind, "sram": sram, "location": loc}
    return {
        "beats": [{"id": b} for b in BEATS],
        "entries": [
            item("sword", "B01_INTRO", "$7EF359=1"),
            item("master_sword", "B07_D4", "$7EF359=2"),
            item("hookshot", "B04_D2", "$7EF342", loc="D2 Tail Palace chest"),
            item("song_healing", "B03_POST_D1", "$7EF3B1 $01", kind="song"),
            item("song_time", "B06_HARBOR_S1", "$7EF3B1 $08", kind="song"),
            item("bottle1", "B01_INTRO", "$7EF35C", kind="bottle"),
            item("korl", "B10_D7", "$7EF439 $01"),
            item("ring", "B01_INTRO", "$7EF3A2 $01", kind="ring"),
        ],
        "flags": [
            {"id": "maku", "name": "Maku met", "sram": "$7EF3D6 $02", "beat": "B01_INTRO"},
            {"id": "dreams", "name": "No dreams", "sram": "$7EF410 $07", "clear_through": "B02_D1"},
        ],
        "early_allowed": [{"entry": "korl", "reason": "beta unlock"}],
    }


def block(**sets):
    b = bytearray(0x500)
    for addr, val in sets.items():
        b[int(addr[1:], 16) - ss.BASE] = val
    b[0x4FE:0x500] = ((0x5A5A - ss.srm.word_sum(b)) & 0xFFFF).to_bytes(2, "little")
    return bytes(b)


def fields(rows):
    return {(r["field"], r["addr"]) for r in rows}


D1_GOOD = {"x7EF359": 1, "x7EF35C": 2, "x7EF3D6": 2, "x7EF3C5": 2, "x7EF36C": 24}


class AuditTests(unittest.TestCase):
    def test_correct_d1_save_passes(self):
        report = save_audit.audit(block(**D1_GOOD), tracker(), "D1")
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["warnings"], [])

    def test_later_item_and_higher_tier_are_errors(self):
        report = save_audit.audit(block(**{**D1_GOOD, "x7EF359": 2, "x7EF342": 1}), tracker(), "D1")
        self.assertFalse(report["ok"])
        self.assertEqual(fields(report["errors"]), {("item", "$7EF359"), ("item", "$7EF342")})

    def test_missing_earned_item_and_song_bits(self):
        report = save_audit.audit(block(**{**D1_GOOD, "x7EF359": 0}), tracker(), "D2")
        self.assertIn(("item", "$7EF359"), fields(report["errors"]))
        self.assertIn(("item bits", "$7EF3B1"), fields(report["errors"]))   # Healing earned before D2
        report = save_audit.audit(block(**{**D1_GOOD, "x7EF3B1": 0x09}), tracker(), "D2")
        self.assertIn(("item bits", "$7EF3B1"), fields(report["errors"]))   # Time is later

    def test_flags_beat_rule_and_clear_through_warning(self):
        report = save_audit.audit(block(**{**D1_GOOD, "x7EF3D6": 0, "x7EF410": 1}), tracker(), "D1")
        self.assertIn(("flag", "$7EF3D6"), fields(report["errors"]))
        self.assertIn(("flag", "$7EF410"), fields(report["warnings"]))
        later = save_audit.audit(block(**{**D1_GOOD, "x7EF410": 1, "x7EF342": 1, "x7EF3B1": 0x81,
                                          "x7EF37A": 0x02}), tracker(), "D3")
        self.assertNotIn(("flag", "$7EF410"), fields(later["warnings"]))  # past clear_through

    def test_bottle_missing_and_allowed_early_are_warnings(self):
        report = save_audit.audit(block(**{**D1_GOOD, "x7EF35C": 0, "x7EF439": 1}), tracker(), "D1")
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(fields(report["warnings"]), {("item", "$7EF35C"), ("item bits", "$7EF439")})

    def test_optional_ring_is_not_checked(self):
        self.assertTrue(save_audit.audit(block(**{**D1_GOOD, "x7EF3A2": 1}), tracker(), "D1")["ok"])

    def test_uncleared_dungeon_items_crystals_and_checksum(self):
        report = save_audit.audit(block(**{**D1_GOOD, "x7EF37C": 3, "x7EF365": 0x80, "x7EF37A": 0x02}),
                                  tracker(), "D1")
        self.assertTrue({("dungeon keys", "$7EF37C"), ("compass", "$7EF364"), ("crystals", "$7EF37A")}
                        <= fields(report["errors"]))
        bad = bytearray(block(**D1_GOOD))
        bad[0x4FE] ^= 1
        self.assertIn(("checksum", "$7EF4FE"), fields(save_audit.audit(bytes(bad), tracker(), "D1")["errors"]))


class BuilderTests(unittest.TestCase):
    def test_every_built_stop_passes_audit_from_an_overfull_base(self):
        # A debug-style base with everything set must still yield clean saves.
        base = bytearray(block())
        for off in range(0x300, 0x4FE):
            base[off] = 0xFF
        for off in range(0x3D9, 0x410):   # name, marker and stats stay as they are
            base[off] = 0
        base[0x4FE:0x500] = b"\0\0"
        base[0x4FE:0x500] = ((0x5A5A - ss.srm.word_sum(base)) & 0xFFFF).to_bytes(2, "little")
        for i, stop in enumerate(ss.STOPS):
            built, info = ss.build_stop(bytes(base), tracker(), i, {})
            report = save_audit.audit(built, tracker(), stop[0])
            self.assertEqual(report["errors"], [], stop[0])

    def test_boots_grant_the_dash_ability_bit(self):
        # The Boots receipt ($4B) sets $7EF379 & $04 in game; a stop save without it cannot dash.
        t = tracker()
        t["entries"].append({"id": "boots", "name": "Boots", "beat": "B04_D2", "kind": "required",
                             "sram": "$7EF355", "location": "Bug Net Kid (Wayward)"})
        base = dict(D1_GOOD, x7EF379=0xFA)
        built, _ = ss.build_stop(block(**base), t, save_audit.stop_index("D3"), {})
        self.assertEqual((built[0x355], built[0x379]), (1, 0xFE))
        self.assertEqual(save_audit.audit(built, t, "D3")["errors"], [])
        before, _ = ss.build_stop(block(**dict(base, x7EF379=0xFE)), t, save_audit.stop_index("D1"), {})
        self.assertEqual((before[0x355], before[0x379]), (0, 0xFA))
        no_bit = bytearray(built)
        no_bit[0x379] = 0xFA
        no_bit[0x4FE:0x500] = ((0x5A5A - ss.srm.word_sum(no_bit[:0x4FE] + b"\0\0")) & 0xFFFF).to_bytes(2, "little")
        self.assertIn("$7EF379", {r["addr"] for r in save_audit.audit(bytes(no_bit), t, "D3")["errors"]})

    def test_songs_set_the_active_bit(self):
        built, _ = ss.build_stop(block(**D1_GOOD), tracker(), save_audit.stop_index("D2"), {})
        self.assertEqual(built[0x3B1], 0x81)


class SaveGateTests(unittest.TestCase):
    """battery_from_bookmark / check_battery (used by farm.py submit) and farm.check_save."""

    def setUp(self):
        import hashlib
        import json
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.atlas = self.tmp / "atlas.json"
        self.atlas.write_text(json.dumps({"tracker": tracker()}))
        img = bytearray(ss.srm.SRM_SIZE)
        img[0:0x500] = block(**D1_GOOD)
        self.srm = self.tmp / "stop_d1.srm"
        self.srm.write_bytes(bytes(img))
        self.rom_sha = "ab" * 32
        self.bookmark = self.tmp / "stop_d1.bookmark.json"
        self.bookmark.write_text(json.dumps({
            "schema": "oracle.playtest-bookmark.v1", "rom": {"sha256": self.rom_sha},
            "cartridge_sram": {"path": str(self.srm), "sha256": hashlib.sha256(img).hexdigest()},
            "audit": {"stop": "D1", "ok": True}}))

    def test_bookmark_gives_battery_and_stop(self):
        self.assertEqual(save_audit.battery_from_bookmark(self.bookmark, self.rom_sha), (self.srm, "D1"))

    def test_bookmark_on_other_rom_or_changed_srm_is_refused(self):
        with self.assertRaisesRegex(ValueError, "job ROM"):
            save_audit.battery_from_bookmark(self.bookmark, "cd" * 32)
        self.srm.write_bytes(self.srm.read_bytes()[:-1] + b"\1")
        with self.assertRaisesRegex(ValueError, "changed"):
            save_audit.battery_from_bookmark(self.bookmark, self.rom_sha)

    def test_check_battery(self):
        self.assertTrue(save_audit.check_battery(self.srm, "D1", atlas=self.atlas)["ok"])
        self.assertFalse(save_audit.check_battery(self.srm, "D2", atlas=self.atlas)["ok"])  # no Healing song

    def test_farm_refuses_failing_battery(self):
        import argparse
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "farm_gate", Path(__file__).resolve().parents[1] / "Scripts/Farm/farm.py")
        farm = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(farm)
        original = save_audit.check_battery
        save_audit.check_battery = lambda path, stop: original(path, stop, atlas=self.atlas)
        try:
            ok = farm.check_save(argparse.Namespace(bookmark=None, stop="D1", battery=str(self.srm), rom=None))
            self.assertEqual((ok["stop"], ok["ok"]), ("D1", True))
            with self.assertRaisesRegex(ValueError, "fails the D2 save check"):
                farm.check_save(argparse.Namespace(bookmark=None, stop="D2", battery=str(self.srm), rom=None))
            self.assertIsNone(farm.check_save(argparse.Namespace(battery=str(self.srm), rom=None)))
        finally:
            save_audit.check_battery = original


class WindowAndMesenTests(unittest.TestCase):
    # D2 = dungeon $0A: keys at $7EF37C + 5, compass bit $0400 (high byte of the word).
    MID_D2 = {**D1_GOOD, "x7EF3B1": 0x81, "x7EF37A": 0x02, "x7EF342": 1, "x7EF381": 2,
              f"x{ss.COMPASS + 1:06X}": 0x04}

    def test_mid_dungeon_save_fits_its_window_not_its_entrance(self):
        # Inside D2 (dungeon $0A) with its keys, compass and the Hookshot found there.
        b = block(**self.MID_D2)
        self.assertFalse(save_audit.audit(b, tracker(), "D2")["ok"])
        self.assertTrue(save_audit.audit_window(b, tracker(), "D2")["ok"])
        self.assertEqual(save_audit.place(b, tracker())["fits"], ["D2"])

    def test_window_still_rejects_items_after_the_next_stop(self):
        b = block(**{**self.MID_D2, "x7EF359": 2})   # Master Sword is a D4-beat item
        self.assertFalse(save_audit.audit_window(b, tracker(), "D2")["ok"])

    def test_reads_save_area_from_a_mesen_state(self):
        import struct
        import tempfile
        import zlib
        wram = bytearray(0x20000)
        wram[0xF000:0xF500] = block(**D1_GOOD)
        body = b"memoryManager.workRam\0" + struct.pack("<I", len(wram)) + bytes(wram)
        comp = zlib.compress(body)
        name = b"oos168x"
        data = (b"MSS" + struct.pack("<2I", 2, 4) + struct.pack("<I", 0) + struct.pack("<5I", 0, 0, 0, 0, 0)
                + struct.pack("<I", len(name)) + name + b"\1" + struct.pack("<2I", len(body), len(comp)) + comp)
        path = Path(tempfile.mkdtemp()) / "s.mss"
        path.write_bytes(data)
        self.assertEqual(save_audit.block_from_mss(path), block(**D1_GOOD))
        self.assertTrue(save_audit.audit(save_audit.block_from_mss(path), tracker(), "D1")["ok"])


if __name__ == "__main__":
    unittest.main()
