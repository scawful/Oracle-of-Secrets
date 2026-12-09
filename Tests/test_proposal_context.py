"""proposal_context.py: private project context for a scratch ROM (hash rewrite, read-only live bundle)."""

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("proposal_context", ROOT / "Scripts/Rooms/proposal_context.py")
ctx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ctx)

DESCRIPTOR = "[project]\nname=T\n\n[rom]\nexpected_hash=0000\nother=1\n"


class ProposalContextTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.live = self.root / "live.yazeproj"
        self.live.mkdir()
        (self.live / "project.yaze").write_text(DESCRIPTOR)
        (self.live / "project.yaze.pre-x").write_text("old")
        (self.live / "rom").write_bytes(b"live")
        (self.live / "source-native").mkdir()
        (self.live / "backups").mkdir()
        self.rom = self.root / "variant.sfc"
        self.rom.write_bytes(b"variant bytes")

    def tearDown(self):
        self.tmp.cleanup()

    def test_rewrites_hash_links_assets_and_leaves_live_bundle_untouched(self):
        out = self.root / "ctx.yazeproj"
        project = ctx.build_context(self.rom, out, self.live)
        self.assertEqual(project.resolve(), (out / "project.yaze").resolve())
        text = project.read_text()
        self.assertIn(f"expected_hash={hashlib.sha1(b'variant bytes').hexdigest()}", text)
        self.assertIn("other=1", text)
        self.assertEqual((out / "rom").resolve(), self.rom.resolve())
        self.assertEqual((out / "source-native").resolve(), (self.live / "source-native").resolve())
        self.assertFalse((out / "project.yaze.pre-x").exists())
        self.assertFalse((out / "backups").exists())
        self.assertEqual((self.live / "project.yaze").read_text(), DESCRIPTOR)
        self.assertEqual((self.live / "rom").read_bytes(), b"live")

    def test_rebuild_after_a_write_tracks_the_new_hash(self):
        out = self.root / "ctx.yazeproj"
        ctx.build_context(self.rom, out, self.live)
        self.rom.write_bytes(b"edited again")
        project = ctx.build_context(self.rom, out, self.live)
        self.assertIn(hashlib.sha1(b"edited again").hexdigest(), project.read_text())

    def test_refuses_to_write_inside_the_live_bundle(self):
        with self.assertRaises(ctx.ContextError):
            ctx.build_context(self.rom, self.live / "ctx.yazeproj", self.live)
        with self.assertRaises(ctx.ContextError):
            ctx.build_context(self.rom, self.live, self.live)

    def test_missing_rom_or_hash_line_is_an_error(self):
        with self.assertRaises(ctx.ContextError):
            ctx.build_context(self.root / "nope.sfc", self.root / "c.yazeproj", self.live)
        (self.live / "project.yaze").write_text("[project]\nname=T\n")
        with self.assertRaises(ctx.ContextError):
            ctx.build_context(self.rom, self.root / "c.yazeproj", self.live)


if __name__ == "__main__":
    unittest.main()
