"""Exercise the stop-save producer, SRAM copies/checksums and live world audit."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import stop_saves as ss


class StopSaveWorldTests(unittest.TestCase):
    def produce(self, world=None, inherited=0x40):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            block = bytearray(ss.srm.BLOCK_SIZE)
            block[ss.SAVED_WORLD - ss.BASE] = inherited
            block[0x484] = 0x02  # unrelated Sky quest progress must survive
            block[0x4FE:0x500] = ((0x5A5A - ss.srm.word_sum(block)) & 0xFFFF).to_bytes(2, "little")
            image = bytearray(ss.srm.SRM_SIZE)
            image[:len(block)] = block
            (root / "base.srm").write_bytes(image)
            tracker = {"entries": [], "flags": [], "beats": [{"id": b} for b in dict.fromkeys(s[2] for s in ss.STOPS)]}
            (root / "atlas.json").write_text(json.dumps({"tracker": tracker}))
            (root / "keys.json").write_text(json.dumps({"Dungeon Key Balance": {"dungeons": []}}))
            args = ["--base", str(root / "base.srm"), "--atlas", str(root / "atlas.json"),
                    "--keys-json", str(root / "keys.json"), "--out", str(root / "out"), "--stop", "D8"]
            if world is not None:
                args += ["--world", world]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ss.main(args), 0)
            produced = (root / "out/stop_d8.srm").read_bytes()
            row = json.loads((root / "out/manifest.json").read_text())["stops"][0]
            for offset in (0, ss.srm.BACKUP_OFFSET):
                copy = produced[offset:offset + ss.srm.BLOCK_SIZE]
                self.assertEqual(ss.srm.word_sum(copy), 0x5A5A)
                self.assertEqual(copy[0x484], 0x02)
                self.assertEqual(copy[ss.SAVED_WORLD - ss.BASE], row["world"]["actual"])
            return row

    def test_default_preserves_inherited_abyss_world(self):
        row = self.produce()
        self.assertEqual(row["world"]["requested"], "preserve")
        self.assertEqual(row["world"]["actual"], 0x40)

    def test_light_fixture_replaces_inherited_world_in_both_valid_sram_copies(self):
        row = self.produce("light")
        self.assertEqual((row["world"]["base"], row["world"]["actual"]), (0x40, 0))
        self.assertTrue(row["audit"]["world"]["ok"])
        self.assertFalse(ss.audit_world(row["world"], 0x40)["ok"])
        self.assertTrue(ss.audit_world(row["world"], 0)["ok"])

    def test_explicit_dark_fixture_from_light_base(self):
        row = self.produce("dark", inherited=0)
        self.assertEqual((row["world"]["base"], row["world"]["actual"]), (0, 0x40))
        self.assertFalse(ss.audit_world(row["world"], 0)["ok"])


class StopSaveVerifyLoadSramTests(unittest.TestCase):
    def _run_verify(self, load_sram_ok):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            out.mkdir()
            rom_path = root / "rom.sfc"
            rom_path.write_bytes(b"\x00" * 64)
            tracker = {
                "entries": [],
                "flags": [],
                "beats": [{"id": b} for b in dict.fromkeys(s[2] for s in ss.STOPS)],
            }
            base_block = bytearray(ss.srm.BLOCK_SIZE)
            base_block[0x4FE:0x500] = ((0x5A5A - ss.srm.word_sum(base_block)) & 0xFFFF).to_bytes(2, "little")
            new_block, info = ss.build_stop(bytes(base_block), tracker, 0, {}, world="light")
            srm_bytes = bytearray(ss.srm.SRM_SIZE)
            srm_bytes[:ss.srm.BLOCK_SIZE] = new_block
            srm_bytes[ss.srm.BACKUP_OFFSET:ss.srm.BACKUP_OFFSET + ss.srm.BLOCK_SIZE] = new_block
            info["file"] = "stop_d1.srm"
            (out / info["file"]).write_bytes(bytes(srm_bytes))

            class _FakeRuntime:
                def __init__(self, _rom):
                    self.boot_calls = 0
                    self.entrance_calls = 0
                    self.closed = False

                def load_sram(self, _data):
                    return load_sram_ok

                def boot_to_playable(self, **_kw):
                    self.boot_calls += 1
                    return {"module": 0x07}

                def read_wram_block(self, addr, length):
                    assert addr == ss.BASE and length == 0x500
                    return new_block

                def u8(self, addr):
                    if addr == ss.SAVED_WORLD:
                        return new_block[ss.SAVED_WORLD - ss.BASE]
                    if addr == ss.MAX_HP:
                        return new_block[ss.MAX_HP - ss.BASE]
                    if addr == 0x7E0010:
                        return 0x07
                    return 0

                def u16(self, addr):
                    if addr == 0x7E00A0:
                        return ss.EXPECTED_ROOM["D1"]
                    return 0

                def enter_entrance(self, _ent, _room):
                    self.entrance_calls += 1

                def save_screenshot(self, dest):
                    Path(dest).write_bytes(b"PNG")

                def save_state(self):
                    return b"LSSF"

                def close(self):
                    self.closed = True

            holder = {}

            def _make_rt(rom):
                rt = _FakeRuntime(rom)
                holder["rt"] = rt
                return rt

            fake_g = types.SimpleNamespace(
                LakeSnesRuntime=_make_rt,
                WRAM_ROOM=0x7E00A0,
                WRAM_MODULE=0x7E0010,
            )
            with mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_g}):
                res = ss.verify(rom_path, out, [info], tracker, "a" * 64)
            shot_exists = (out / "stop_d1_entry.png").exists()
            bookmark_exists = (out / "stop_d1.bookmark.json").exists()
            return res, holder["rt"], shot_exists, bookmark_exists

    def test_verify_load_sram_false_marks_stop_failed_without_boot(self):
        res, rt, shot_exists, bookmark_exists = self._run_verify(False)
        row = res["stops"][0]
        self.assertFalse(row["ok"])
        self.assertIn("RuntimeError", row["error"])
        self.assertIn("load_sram returned False", row["error"])
        self.assertIn(f"size={ss.srm.SRM_SIZE}", row["error"])
        self.assertEqual(rt.boot_calls, 0)
        self.assertEqual(rt.entrance_calls, 0)
        self.assertFalse(shot_exists)
        self.assertFalse(bookmark_exists)
        self.assertTrue(rt.closed)

    def test_verify_load_sram_true_passes_and_writes_bookmark_control(self):
        res, rt, shot_exists, bookmark_exists = self._run_verify(True)
        row = res["stops"][0]
        self.assertTrue(row["ok"], row)
        self.assertNotIn("error", row)
        self.assertEqual(rt.boot_calls, 1)
        self.assertEqual(rt.entrance_calls, 1)
        self.assertTrue(shot_exists)
        self.assertTrue(bookmark_exists)
        self.assertTrue(rt.closed)


if __name__ == "__main__":
    unittest.main()
