"""Hand edits of MC kit tiles (made in yaze) must survive every generator."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import kit_hand_edits as khe  # noqa: E402
import sheet_codec  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402
import yaze_4bpp_kit as k4  # noqa: E402

REPO = HERE.parents[1]
ASSET = "d3_kalyxo_sewer"  # page 0 = d3_kalyxo_prison.slot1 (shared), page 1 = d3_kalyxo_sewer.slot3


class KitHandEditsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        man = json.loads((REPO / khe.MANIFEST_REL).read_text())
        entry = next(a for a in man["assets"] if a["id"] == ASSET)
        self.entry = entry
        (self.root / khe.MANIFEST_REL).parent.mkdir(parents=True)
        (self.root / khe.MANIFEST_REL).write_text(json.dumps({**man, "assets": [entry]}))
        for rel in [entry["yaze_4bpp_bin"], entry["editable_png"], entry["yaze_pal"],
                    *entry["companion_pals"].values()]:
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / rel, self.root / rel)
        kits = self.root / khe.KITS_REL
        kits.mkdir(parents=True)
        for kit in ("d3_kalyxo_prison", "d3_kalyxo_sewer"):
            shutil.copy(REPO / khe.KITS_REL / f"{kit}.kit.json", kits)
        for p in entry["tile_layout"]["pages"]:
            shutil.copy(REPO / khe.KITS_REL / p["kit_sheet"], kits)
        words = self.root / khe.WORDS_REL
        words.mkdir(parents=True)
        shutil.copy(REPO / khe.WORDS_REL / "d3_kalyxo_sewer.words.json", words)
        self.sheet = "d3_kalyxo_sewer.slot3.txt"

    def tearDown(self):
        self.tmp.cleanup()

    def yaze_save(self, page: int, char: int, value: int):
        """What yaze's graphics editor does on save: rewrite the bin, nothing else."""
        binp = self.root / self.entry["yaze_4bpp_bin"]
        g = k4.decode_yaze_4bpp_sheet(binp.read_bytes())
        tx, ty = (char & 15) * 8, page * 32 + (char >> 4) * 8
        for y in range(8):
            g[ty + y][tx:tx + 8] = [value] * 8
        binp.write_bytes(k4.encode_yaze_4bpp_sheet(g))

    def sheet_cell(self, sheet: str, char: int):
        g = sheet_codec.text_to_grid((self.root / khe.KITS_REL / sheet).read_text())
        return khe._cell(g, char)

    def test_yaze_edit_is_pinned_and_survives_a_generator(self):
        before = (self.root / khe.KITS_REL / self.sheet).read_text()
        self.yaze_save(1, 0x07, 5)
        # an unsynced save is caught by build --check
        self.assertTrue(any("not synced" in m for m in khe.enforce(self.root, check=True)))
        msgs = khe.yaze_sync(ASSET, root=self.root, build=False)
        self.assertTrue(any("$0C7" in m for m in msgs), msgs)
        self.assertEqual(self.sheet_cell(self.sheet, 0x07), ["55555555"] * 8)
        led = json.loads((self.root / khe.LEDGER_REL).read_text())
        self.assertEqual(list(led["chars"][self.sheet]), ["$0C7"])
        kit = json.loads((self.root / khe.KITS_REL / "d3_kalyxo_sewer.kit.json").read_text())
        g = sheet_codec.text_to_grid((self.root / khe.KITS_REL / self.sheet).read_text())
        sha = __import__("hashlib").sha256(bytes(sheet_codec.grid_to_sheet(g))).hexdigest()
        self.assertEqual(kit["sheets"][0]["decoded_sha256"], sha)
        self.assertIn("0C7", kit["in_place"])  # verify-rom accepts the owned glyph
        self.assertEqual(khe.enforce(self.root, check=True), [])
        # any generator (wave builders, restore_corner_beams.py apply, ...) rewrites the sheet
        (self.root / khe.KITS_REL / self.sheet).write_text(before)
        self.assertTrue(any("$0C7" in m and "overwritten" in m for m in khe.enforce(self.root, check=True)))
        khe.enforce(self.root)
        self.assertEqual(self.sheet_cell(self.sheet, 0x07), ["55555555"] * 8)
        self.assertEqual(khe.enforce(self.root, check=True), [])
        ok, detail = ysync.check_asset(self.entry, root=self.root)
        self.assertTrue(ok, detail)

    def test_generator_change_refreshes_the_yaze_page(self):
        g = sheet_codec.text_to_grid((self.root / khe.KITS_REL / self.sheet).read_text())
        khe._put_cell(g, 0x10, ["33333333"] * 8)
        (self.root / khe.KITS_REL / self.sheet).write_text(sheet_codec.grid_to_text(g))
        self.assertTrue(any("does not show" in m for m in khe.enforce(self.root, check=True)))
        khe.enforce(self.root)
        page = k4.decode_yaze_4bpp_sheet((self.root / self.entry["yaze_4bpp_bin"]).read_bytes())[32:64]
        self.assertEqual(khe._cell(page, 0x10), ["33333333"] * 8)
        self.assertFalse((self.root / khe.LEDGER_REL).exists())  # a generator change is not a hand edit

    def test_shared_sheet_edit_reaches_every_page(self):
        self.yaze_save(0, 0x01, 6)  # page 0 is d3_kalyxo_prison.slot1, shared by prison + sewer
        khe.yaze_sync(ASSET, root=self.root, build=False)
        self.assertEqual(self.sheet_cell("d3_kalyxo_prison.slot1.txt", 0x01), ["66666666"] * 8)

    def test_pinned_words_are_restored_and_unpin_releases(self):
        wp = self.root / khe.WORDS_REL / "d3_kalyxo_sewer.words.json"
        doc = json.loads(wp.read_text())
        orig = doc["classes"]["100"][3]
        led = khe._ledger(self.root)
        led["words"]["d3_kalyxo_sewer.words.json"] = {"100": {"3": "$1ABC"}}
        khe._save_ledger(self.root, led)
        self.assertTrue(khe.enforce(self.root, check=True))
        khe.enforce(self.root)
        self.assertEqual(json.loads(wp.read_text())["classes"]["100"][3], "$1ABC")
        khe.unpin(self.root, None, [], "d3_kalyxo_sewer.words.json", ["100"])
        doc["classes"]["100"][3] = orig
        wp.write_text(json.dumps(doc, indent=1) + "\n")
        self.assertEqual(khe.enforce(self.root, check=True), [])

    def test_copy_object_moves_one_kits_tiles_into_another(self):
        cfg = json.loads((REPO / khe.WORDS_REL / "wall_profiles.json").read_text())
        shutil.copy(REPO / khe.WORDS_REL / "wall_profiles.json", self.root / khe.WORDS_REL)
        src = "d2_tail_palace"
        kit = json.loads((REPO / khe.KITS_REL / f"{src}.kit.json").read_text())
        shutil.copy(REPO / khe.KITS_REL / f"{src}.kit.json", self.root / khe.KITS_REL)
        for s in kit["sheets"]:
            shutil.copy(REPO / khe.KITS_REL / s["source"], self.root / khe.KITS_REL)
        words = next(p["words"] for p in cfg["profiles"] if p["name"] == kit["profile"])
        shutil.copy(REPO / khe.WORDS_REL / words, self.root / khe.WORDS_REL)
        _, sw = khe._kit_words(self.root, src)
        s_sheets = khe._kit_slot_sheets(self.root, src)
        first = int(sw["001"][0][1:], 16) & 0x3FF  # make the source differ: D2 and D3 walls share pixels today
        g = sheet_codec.text_to_grid((self.root / khe.KITS_REL / s_sheets[first >> 6]).read_text())
        khe._put_cell(g, first & 0x3F, ["32323232"] * 8)
        (self.root / khe.KITS_REL / s_sheets[first >> 6]).write_text(sheet_codec.grid_to_text(g))
        msgs = khe.copy_object(src, "d3_kalyxo_sewer", ["001"], root=self.root)
        self.assertTrue(any("also draws" in m for m in msgs), msgs)  # shared chars are called out
        _, dw = khe._kit_words(self.root, "d3_kalyxo_sewer")
        d_sheets = khe._kit_slot_sheets(self.root, "d3_kalyxo_sewer")
        for a, b in zip(sw["001"], dw["001"]):
            cs, cd = int(a[1:], 16) & 0x3FF, int(b[1:], 16) & 0x3FF
            self.assertEqual(self.sheet_cell(d_sheets[cd >> 6], cd & 0x3F),
                             self.sheet_cell(s_sheets[cs >> 6], cs & 0x3F))
        self.assertTrue(any("copied and pinned" in m for m in msgs), msgs)  # pinned like a yaze edit
        self.assertTrue(json.loads((self.root / khe.LEDGER_REL).read_text())["chars"])
        self.assertEqual(khe.enforce(self.root, check=True), [])
        # Synthesize a char-reuse mismatch in the temp fixture (commit fd1925d9b aligned d2/d3 class 104)
        src_words_path = self.root / khe.WORDS_REL / words
        src_doc = json.loads(src_words_path.read_text())
        src_doc["classes"]["104"][1] = src_doc["classes"]["104"][0]
        src_words_path.write_text(json.dumps(src_doc, indent=1) + "\n")
        with self.assertRaises(SystemExit) as cm:  # different char reuse: refuse, do it by hand in yaze
            khe.copy_object(src, "d3_kalyxo_sewer", ["104"], root=self.root, dry_run=True)
        self.assertIn("reuse chars differently", str(cm.exception))


class RepoInvariantTest(unittest.TestCase):
    def test_every_kit_sheet_has_one_yaze_page(self):
        bound = {s for _a, _i, s in khe.bound_pages(REPO)}
        for kj in (REPO / khe.KITS_REL).glob("*.kit.json"):
            for s in json.loads(kj.read_text()).get("sheets") or []:
                self.assertIn(s["source"], bound, f"{s['source']} has no yaze page in the manifest")

    def test_repo_pages_pins_and_sheets_agree(self):
        self.assertEqual(khe.enforce(REPO, check=True), [])

    def test_bound_assets_sync_through_kit_hand_edits(self):
        man = json.loads((REPO / khe.MANIFEST_REL).read_text())
        for a in man["assets"]:
            if any(p.get("kit_sheet") for p in a["tile_layout"].get("pages", [])):
                self.assertEqual(a["sync_command"],
                                 f"python3 Scripts/Generate/kit_hand_edits.py yaze-sync {a['id']}")


if __name__ == "__main__":
    unittest.main()
