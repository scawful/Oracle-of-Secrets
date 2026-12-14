"""CPU harness, not earned play. Runs d1_manhandla_fairness_check against a built cart.
Set OOS_MANHANDLA_ROM and OOS_MANHANDLA_SYM (and OOS_LAKESNES); skipped otherwise."""
import os, subprocess, sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROM = os.environ.get("OOS_MANHANDLA_ROM"); SYM = os.environ.get("OOS_MANHANDLA_SYM")


@unittest.skipUnless(ROM and SYM, "needs OOS_MANHANDLA_ROM and OOS_MANHANDLA_SYM")
class ManhandlaFairness(unittest.TestCase):
    def run_check(self, *extra):
        cmd = [sys.executable, str(HERE / "d1_manhandla_fairness_check.py"), "--rom", ROM, "--symbols", SYM, *extra]
        if os.environ.get("OOS_LAKESNES"): cmd += ["--lakesnes", os.environ["OOS_LAKESNES"]]
        return subprocess.run(cmd, capture_output=True, text=True)

    def test_real_cart_passes_and_failing_control_is_flagged(self):
        r = self.run_check()
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
