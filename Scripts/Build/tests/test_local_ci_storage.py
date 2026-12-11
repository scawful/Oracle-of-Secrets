"""Test the real local CI materializer without a build or cartridge."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_ci  # noqa: E402


class WorkspaceStorage(unittest.TestCase):
    def test_private_workspace(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in (".git", ".context", ".claude", "__pycache__"):
                (root / name).mkdir()
                (root / name / "unused").write_bytes(b"ignored")
            data = os.urandom(65536)
            (root / "source").write_bytes(data)
            (root / "link").symlink_to("source")
            copy = local_ci.materialize_workspace(root)
            self.addCleanup(shutil.rmtree, copy)
            self.assertEqual(sorted(p.name for p in copy.iterdir()), ["link", "source"])
            self.assertTrue((copy / "link").is_symlink())
            self.assertFalse((copy / "source").samefile(root / "source"))
            self.assertEqual((copy / "source").read_bytes(), data)
            (copy / "source").write_bytes(b"edit")
            self.assertEqual((root / "source").read_bytes(), data)
