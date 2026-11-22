import errno
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dev_project_build as dev


class DevBuildPublishTest(unittest.TestCase):
    def test_failure_restores_prior_output_set(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            incoming = root / "candidate/oos168x.sfc"
            output = root / "output/oos168x.sfc"
            incoming.parent.mkdir()
            output.parent.mkdir()
            suffixes = (".sym", ".mlb", ".sfc")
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
                    dev._publish(incoming, output)
            for suffix in suffixes:
                self.assertEqual(output.with_suffix(suffix).read_text(), f"old {suffix}")

            dev._publish(incoming, output)
            for suffix in suffixes:
                self.assertEqual(output.with_suffix(suffix).read_text(), f"new {suffix}")

    def test_refuses_aliased_output(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            incoming = root / "candidate/oos168x.sfc"
            output = root / "output/oos168x.sfc"
            incoming.parent.mkdir()
            output.parent.mkdir()
            for suffix in (".sym", ".mlb", ".sfc"):
                incoming.with_suffix(suffix).write_text(f"new {suffix}")
            original = root / "editing.sfc"
            original.write_text("editing ROM")
            output.symlink_to(original)
            with self.assertRaisesRegex(ValueError, "unaliased regular file"):
                dev._publish(incoming, output)
            self.assertTrue(output.is_symlink())
            self.assertEqual(original.read_text(), "editing ROM")
