import errno
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dev_project_build as dev
import package_beta_bps as pack


class DevBuildPublishTest(unittest.TestCase):
    def test_build_snapshots_collision_document_saved_in_bundle(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            code = root / "checkout"
            collision = code / "Data/dungeons/custom_collision.json"
            collision.parent.mkdir(parents=True)
            collision.write_text('{"rooms": {}}')
            project = root / "Edit.yazeproj"
            project.mkdir()
            (project / "rom").write_bytes(b"edit target")
            saved = project / "painted.json"
            saved.write_text('{"rooms": {"0x65": [[1, 8]]}}')
            descriptor = project / "project.yaze"
            descriptor.write_text("[files]\nrom_filename=rom\ncustom_collision_json=painted.json\n")
            compiler = code / "Scripts/Build/authoring_bundle_build.py"
            compiler.parent.mkdir(parents=True)
            compiler.write_text(
                "import configparser\nfrom pathlib import Path\n"
                "cfg = configparser.ConfigParser()\ncfg.read('project.yaze')\n"
                "source = Path(cfg['files']['custom_collision_json'])\n"
                "assert source == Path('source-native/Data/dungeons/custom_collision.json')\n"
                "Path('source-native/Roms/oos168x.sfc').write_bytes(source.read_bytes())\n"
            )
            built, _ = pack.run_isolated_rev5_build(
                descriptor, sandbox_dir=root / "compiler", repo_root=code)
            self.assertEqual(built.read_bytes(), saved.read_bytes())
            self.assertEqual(collision.read_text(), '{"rooms": {}}')

    def test_saved_project_can_relocate_independent_night_rosters(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Generate"))
        import sync_sprite_sets_night_p2_vram as sync
        profile = json.loads(sync.OUT_JSON.read_text())["profiles"]["yazeproj_rev5"]
        st = sync.st
        with tempfile.TemporaryDirectory() as scratch:
            rom = Path(scratch) / "authoring.sfc"
            asm = Path(scratch) / "snapshot.asm"
            data = bytearray(0x400000)
            for table in st.OW_SPR_PTRS_EXPANDED:
                data[table:table + 0x140] = (0x8100).to_bytes(2, "little") * 0xA0
            data[st.snes_to_pc(0x098100)] = 0xFF
            for i, row in enumerate(profile["maps"]):
                area = int(row["map_id"], 16)
                ptr = 0xD300 + i * 0x20
                pc = st.snes_to_pc(0x090000 | ptr)
                slot = st.OW_SPR_PTRS_EXPANDED[2] + area * 2
                data[slot:slot + 2] = ptr.to_bytes(2, "little")
                for entry, sid in zip(row["entries"], row["before_sprite_ids"]):
                    data[pc:pc + 3] = bytes([entry["y"], entry["x"], int(sid, 16)])
                    pc += 3
                data[pc] = 0xFF
            rom.write_bytes(data)
            sync.bind_project_rosters(rom, sync.OUT_JSON, asm)
            self.assertIn("org $09D300", asm.read_text())
            self.assertEqual(rom.read_bytes(), data)
            data[st.OW_SPR_PTRS_EXPANDED[0]:st.OW_SPR_PTRS_EXPANDED[0] + 2] = bytes([0, 0xD3])
            rom.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "overlaps"):
                sync.bind_project_rosters(rom, sync.OUT_JSON, asm)

    def test_failure_restores_prior_output_set(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            incoming = root / "candidate/oos168x.sfc"
            output = root / "output/oos168x.sfc"
            incoming.parent.mkdir()
            output.parent.mkdir()
            suffixes = (".sym", ".mlb", ".build.json", ".sfc")
            incoming.with_suffix(".manifest.json").write_text("new ownership")
            manifest = output.parent / "hack_manifest.json"
            manifest.write_text("old ownership")
            for suffix in suffixes:
                incoming.with_suffix(suffix).write_text(f"new {suffix}")
                output.with_suffix(suffix).write_text(f"old {suffix}")
            replace = dev.os.replace

            def fail_before_rom(source, target):
                if target == output:
                    raise OSError(errno.ENOSPC, "fixture: no space left")
                replace(source, target)

            with mock.patch.object(dev.os, "replace", side_effect=fail_before_rom):
                with self.assertRaises(OSError):
                    dev._publish(incoming, output, publish_manifest=True)
            self.assertEqual(manifest.read_text(), "old ownership")
            for suffix in suffixes:
                self.assertEqual(output.with_suffix(suffix).read_text(), f"old {suffix}")

            dev._publish(incoming, output, publish_manifest=True)
            self.assertEqual(manifest.read_text(), "new ownership")
            for suffix in suffixes:
                self.assertEqual(output.with_suffix(suffix).read_text(), f"new {suffix}")

    def test_refuses_aliased_output(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            incoming = root / "candidate/oos168x.sfc"
            output = root / "output/oos168x.sfc"
            incoming.parent.mkdir()
            output.parent.mkdir()
            for suffix in (".sym", ".mlb", ".build.json", ".sfc"):
                incoming.with_suffix(suffix).write_text(f"new {suffix}")
            original = root / "editing.sfc"
            original.write_text("editing ROM")
            output.symlink_to(original)
            with self.assertRaisesRegex(ValueError, "unaliased regular file"):
                dev._publish(incoming, output)
            self.assertTrue(output.is_symlink())
            self.assertEqual(original.read_text(), "editing ROM")
