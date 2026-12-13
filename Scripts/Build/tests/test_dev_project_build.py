import errno
import json
import os
import shutil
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

    def test_build_isolates_project_support_mutations(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            code = root / "checkout"
            project = root / "Edit.yazeproj"
            preview = project / "assets/graphics-preview/preview-v1.json"
            preview.parent.mkdir(parents=True)
            preview.write_text('{"version": 1, "transfers": []}', encoding="utf-8")
            project_note = project / "project/notes.txt"
            project_note.parent.mkdir(parents=True)
            project_note.write_text("orig project", encoding="utf-8")
            transfer_id = project / "transfer/producer-identity.json"
            transfer_id.parent.mkdir(parents=True)
            transfer_id.write_text('{"producer": "yaze"}', encoding="utf-8")
            native_save = project / "project.yaze.native-save.json"
            native_save.write_text('{"receipt": 1}', encoding="utf-8")
            (project / "rom").write_bytes(b"edit target")
            descriptor = project / "project.yaze"
            descriptor.write_text(
                "[files]\nrom_filename=rom\n"
                "overworld_graphics_preview=assets/graphics-preview/preview-v1.json\n",
                encoding="utf-8",
            )
            compiler = code / "Scripts/Build/authoring_bundle_build.py"
            compiler.parent.mkdir(parents=True)
            compiler.write_text(
                "import os\nfrom pathlib import Path\n"
                "assert 'YAZE_NATIVE_SAVE_RECEIPT' not in os.environ\n"
                "for rel in (\n"
                "    'assets',\n"
                "    'project',\n"
                "    'transfer',\n"
                "    'project.yaze.native-save.json',\n"
                "    'assets/graphics-preview/preview-v1.json',\n"
                "):\n"
                "    assert not Path(rel).is_symlink(), f'unexpected symlink: {rel}'\n"
                "Path('assets/graphics-preview/preview-v1.json').write_text('{\"mutated\": true}', encoding='utf-8')\n"
                "Path('assets/graphics-preview/leaked.4bpp').write_bytes(b'leaked')\n"
                "Path('project/notes.txt').write_text('mutated project', encoding='utf-8')\n"
                "Path('transfer/producer-identity.json').write_text('{\"mutated\": true}', encoding='utf-8')\n"
                "Path('project.yaze.native-save.json').write_text('{\"mutated\": true}', encoding='utf-8')\n"
                "Path('source-native/Roms/oos168x.sfc').write_bytes(b'built rom')\n",
                encoding="utf-8",
            )
            sandbox = root / "compiler"
            env = dict(os.environ, YAZE_NATIVE_SAVE_RECEIPT=str(native_save))
            built, _ = pack.run_isolated_rev5_build(
                descriptor, sandbox_dir=sandbox, repo_root=code, environment=env)
            self.assertEqual(built.read_bytes(), b"built rom")
            self.assertEqual(preview.read_text(encoding="utf-8"), '{"version": 1, "transfers": []}')
            self.assertFalse((project / "assets/graphics-preview/leaked.4bpp").exists())
            self.assertEqual(project_note.read_text(encoding="utf-8"), "orig project")
            self.assertEqual(transfer_id.read_text(encoding="utf-8"), '{"producer": "yaze"}')
            self.assertEqual(native_save.read_text(encoding="utf-8"), '{"receipt": 1}')
            self.assertEqual((sandbox / "assets/graphics-preview/leaked.4bpp").read_bytes(), b"leaked")

    def test_build_reads_copied_support_assets_and_returns_rom(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            code = root / "checkout"
            project = root / "Edit.yazeproj"
            tile = project / "assets/graphics-preview/tile.4bpp"
            tile.parent.mkdir(parents=True)
            tile.write_bytes(b"\x01\x02\x03\x04")
            preview = project / "assets/graphics-preview/preview-v1.json"
            preview.write_text(
                json.dumps({"transfers": [{"path": "assets/graphics-preview/tile.4bpp"}]}),
                encoding="utf-8",
            )
            (project / "rom").write_bytes(b"base rom")
            descriptor = project / "project.yaze"
            descriptor.write_text(
                "[files]\nrom_filename=rom\n"
                "overworld_graphics_preview=assets/graphics-preview/preview-v1.json\n",
                encoding="utf-8",
            )
            compiler = code / "Scripts/Build/authoring_bundle_build.py"
            compiler.parent.mkdir(parents=True)
            compiler.write_text(
                "import configparser, json\nfrom pathlib import Path\n"
                "cfg = configparser.ConfigParser(interpolation=None)\n"
                "cfg.read('project.yaze', encoding='utf-8')\n"
                "preview_path = Path(cfg['files']['overworld_graphics_preview'])\n"
                "assert not preview_path.is_symlink()\n"
                "preview = json.loads(preview_path.read_text(encoding='utf-8'))\n"
                "tile_bytes = Path(preview['transfers'][0]['path']).read_bytes()\n"
                "rom_bytes = Path(cfg['files']['rom_filename']).read_bytes()\n"
                "Path('source-native/Roms/oos168x.sfc').write_bytes(rom_bytes + tile_bytes)\n"
                "Path('source-native/Roms/oos168x.sym').write_bytes(b'sym')\n",
                encoding="utf-8",
            )
            sandbox = root / "compiler"
            built_rom, built_sym = pack.run_isolated_rev5_build(
                descriptor, sandbox_dir=sandbox, repo_root=code)
            self.assertEqual(built_rom, sandbox / "source-native/Roms/oos168x.sfc")
            self.assertEqual(built_sym, sandbox / "source-native/Roms/oos168x.sym")
            self.assertEqual(built_rom.read_bytes(), b"base rom\x01\x02\x03\x04")
            self.assertEqual(built_sym.read_bytes(), b"sym")
            self.assertEqual(tile.read_bytes(), b"\x01\x02\x03\x04")

    def test_support_copy_handles_readonly_and_symlinks_cleanly(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            project = root / "Edit.yazeproj"
            ro_dir = project / "assets/readonly_dir"
            ro_dir.mkdir(parents=True)
            ro_file = ro_dir / "data.bin"
            ro_file.write_bytes(b"ro")
            outside = root / "outside.txt"
            outside.write_text("outside original", encoding="utf-8")
            (project / "assets/linked.txt").symlink_to(outside)
            (project / "assets/broken.txt").symlink_to(root / "does_not_exist")
            (project / "assets/self_loop").symlink_to(project / "assets")
            (project / "project").mkdir(parents=True)
            (project / "project/to_bundle").symlink_to(project)
            sandbox = project / ".workspace/dev-builds/compiler-test"
            os.chmod(ro_file, 0o444)
            os.chmod(ro_dir, 0o555)
            try:
                pack._copy_project_support_isolated(project, sandbox)
                self.assertEqual((sandbox / "assets/readonly_dir/data.bin").read_bytes(), b"ro")
                copied_link = sandbox / "assets/linked.txt"
                self.assertFalse(copied_link.is_symlink())
                self.assertEqual(copied_link.read_text(encoding="utf-8"), "outside original")
                copied_link.write_text("sandbox mutated", encoding="utf-8")
                self.assertEqual(outside.read_text(encoding="utf-8"), "outside original")
                self.assertFalse((sandbox / "assets/broken.txt").exists())
                self.assertFalse((sandbox / "assets/broken.txt").is_symlink())
                self.assertFalse((sandbox / "assets/self_loop").exists())
                self.assertFalse((sandbox / "project/to_bundle").exists())
                shutil.rmtree(sandbox)
                self.assertFalse(sandbox.exists())
            finally:
                os.chmod(ro_dir, 0o700)
                os.chmod(ro_file, 0o600)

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
