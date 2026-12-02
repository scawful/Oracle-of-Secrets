import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LOCATOR = ROOT / "Scripts/Build/z3ed_locator.sh"


def make_exe(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755)
    return path


class Z3edLocatorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.repo = self.root / "work" / "oracle"
        self.repo.mkdir(parents=True)
        self.bin = self.root / "bin"
        self.bin.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def find(self, **extra):
        env = {"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin"}
        env.update(extra)
        script = f'source "{LOCATOR}"; oos_find_z3ed "{self.repo}"'
        return subprocess.run(["bash", "-c", script], env=env,
                              capture_output=True, text=True)

    def test_override(self):
        explicit = make_exe(self.bin / "private-z3ed")
        self.assertEqual(self.find(OOS_Z3ED_BIN=str(explicit)).stdout.strip(), str(explicit.resolve()))
        self.assertNotEqual(self.find(OOS_Z3ED_BIN="/missing").returncode, 0)

    def test_channel_advances_and_bad_receipt_fails_closed(self):
        import hashlib
        base = self.home / ".local/yaze/daily"
        current = base / "current"
        make_exe(self.bin / "z3ed")
        for release in ("first", "second"):
            exe = make_exe(base / release / "z3ed")
            receipt = exe.parent / "BUILD_INFO.txt"
            receipt.write_text("channel=daily\ndirty=false\ncli_sha256=" + hashlib.sha256(exe.read_bytes()).hexdigest())
            if current.is_symlink():
                current.unlink()
            current.symlink_to(exe.parent)
            self.assertEqual(self.find().stdout.strip(), str(exe.resolve()))
        receipt.write_text("channel=dev\n")
        self.assertNotEqual(self.find().returncode, 0)

    def test_unmanaged_host_path(self):
        exe = make_exe(self.bin / "z3ed")
        self.assertEqual(self.find().stdout.strip(), str(exe.resolve()))

    def test_build_stages_use_locator(self):
        source = (ROOT / "Scripts/Build/build_rom.sh").read_text()
        self.assertIn('source "$repo_root/Scripts/Build/z3ed_locator.sh"', source)
        self.assertIn('native_z3ed="$(oos_find_z3ed "$repo_root")"', source)
        self.assertIn('z3ed_cli="$(oos_find_z3ed "$repo_root" 2>/dev/null || true)"', source)


if __name__ == "__main__":
    unittest.main()
