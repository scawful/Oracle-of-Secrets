"""D8 source-only OOSG bindings preserve runtime tables and fail closed."""
import copy
import json
from pathlib import Path
import sys
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
import gen_wall_profiles as gwp


class PreviewBindingsTest(unittest.TestCase):
    def setUp(self):
        self.kit = json.loads((gwp.KITS_DIR / "d8_spire_marble.kit.json").read_text())
        self.entry = next(r for r in self.kit["oosg_remaps"] if r.get("preview_only"))

    def test_four_literal_bindings_keep_two_runtime_remaps(self):
        previews = [r for r in self.kit["oosg_remaps"] if r.get("preview_only")]
        self.assertEqual([gwp.hx(r["oosg_sheet"]) for r in previews], [0xE9, 0xEB, 0xED, 0xEE])
        for entry in previews:
            gwp.validate_preview_binding(self.kit, entry)
        self.assertEqual([gwp.hx(r["oosg_sheet"]) for r in gwp.runtime_oosg_remaps(self.kit)], [0xEF, 0xF1])

    def test_rejects_nonidentity_world_type_and_bad_hash(self):
        for change, message in [({"remap_from": "0x00"}, "identity"),
                                ({"world": 2}, "world 3"),
                                ({"preview_only": "true"}, "boolean"),
                                ({"decoded_sha256": "0" * 64}, "source/hash"),
                                ({"source": "../outside.txt"}, "source/hash")]:
            with self.subTest(change=change):
                entry = dict(self.entry, **change)
                with self.assertRaisesRegex(SystemExit, message):
                    gwp.validate_preview_binding(self.kit, entry)

    def test_rejects_incomplete_room_binding(self):
        self.kit["rooms"].pop()
        with self.assertRaisesRegex(SystemExit, "profile bindings"):
            gwp.validate_preview_binding(self.kit, self.entry)

    def test_rejects_room_world_override_and_duplicate_registry(self):
        original = json.loads((ROOT / "Data/graphics/source_sprite_sheets.json").read_text())
        for mode in ("room", "duplicate", "wrong_content"):
            spec = copy.deepcopy(original)
            if mode == "room":
                spec["window_worlds"].append({"room": "090", "world": 2})
            elif mode == "duplicate":
                spec["sheets"].append(next(s for s in spec["sheets"] if gwp.hx(s.get("global_sheet")) == 0xE9 and 3 in s.get("worlds", [])))
            else:
                row = next(s for s in spec["sheets"] if gwp.hx(s.get("global_sheet")) == 0xE9 and 3 in s.get("worlds", []))
                row["decoded_sha256"] = self.entry["decoded_sha256"] = "0" * 64
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                (root / "Data/graphics/sky_tower").mkdir(parents=True)
                (root / "Data/graphics/source_sprite_sheets.json").write_text(json.dumps(spec))
                source = Path(self.entry["source"])
                (root / source).write_bytes((ROOT / source).read_bytes())
                with mock.patch.object(gwp, "REPO", root):
                    with self.assertRaisesRegex(SystemExit, "override|one registered|decoded source hash"):
                        gwp.validate_preview_binding(self.kit, self.entry)

    def test_generated_runtime_matches_control_without_preview_entries(self):
        kits = gwp.load_kits()
        baseline = copy.deepcopy(kits)
        for kit in baseline:
            kit["oosg_remaps"] = gwp.runtime_oosg_remaps(kit)
        bins = gwp.kit_streams()
        candidate = gwp.render_kits(bins)
        with mock.patch.object(gwp, "load_kits", return_value=baseline):
            control = gwp.render_kits(bins)
            control_profiles = gwp.render()
        self.assertEqual(gwp.render(), control_profiles)
        # These are assembly-time checks only: no emitted data or instructions.
        start = candidate.index('assert !ENABLE_SKY_ROOM_SKY == 1, "d8_spire_marble preview')
        end = candidate.index('\nendif\n', start) + len('\nendif\n')
        guards = candidate[start:end]
        self.assertIn("staged room world", guards)
        self.assertEqual(candidate[:start] + candidate[end:], control)
        self.assertIn("!WallSel_SyncRemapTableBytes = 24", candidate)

    @unittest.skipUnless(shutil.which("asar"), "asar required for staged-world guard control")
    def test_assembler_rejects_staged_world_conflict_and_disabled_source(self):
        candidate = gwp.render_kits(gwp.kit_streams())
        start = candidate.index('assert !ENABLE_SKY_ROOM_SKY == 1, "d8_spire_marble preview')
        end = candidate.index('\nendif\n', start) + len('\nendif\n')
        guards = candidate[start:end]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for world, flag, expected in [(3, 1, True), (2, 1, False), (3, 0, False)]:
                with self.subTest(world=world, flag=flag):
                    rom = root / f"world{world}-flag{flag}.sfc"
                    source = root / "fixture.asm"
                    source.write_text(f"lorom\norg $008000\ndb $C0,$01\norg $008100\ndw $0090\ndb ${world:02X}\n")
                    made = subprocess.run([shutil.which("asar"), "--no-title-check", str(source), str(rom)], capture_output=True, text=True)
                    self.assertEqual(made.returncode, 0, made.stderr)
                    before = rom.read_bytes()
                    source.write_text("lorom\nGfxSheet_WorldSelect = $008000\nGfxSheet_WorldSelectRooms = $008100\n!GfxSheet_WorldSelectOwned = 0\n"
                                      + f"!ENABLE_SKY_ROOM_SKY = {flag}\n" + guards)
                    result = subprocess.run([shutil.which("asar"), "--no-title-check", str(source), str(rom)], capture_output=True, text=True)
                    self.assertEqual(result.returncode == 0, expected, result.stderr)
                    if not expected:
                        self.assertIn("preview binding", result.stderr)
                    self.assertEqual(rom.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
