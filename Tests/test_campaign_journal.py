"""Prove compact append, crash recovery and compatible final receipts."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))
import campaign_journal as journal


class CampaignJournalTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        self.run = {"status": "running", "initial": None, "steps": [], "frames_run": 0,
                    "decision_count": 0, "player_history": [{"action": "inherited"}]}
        journal.write(self.out, self.run, "start")
        self.snapshot = (self.out / journal.RECEIPT).read_bytes()
        self.run["initial"] = {"image": "initial.png", "frame": 0, "observer": {"marker": 4}}
        journal.write(self.out, self.run, "initial")

    def step(self, extra=None):
        before = self.run["steps"][-1]["after"] if self.run["steps"] else self.run["initial"]
        if extra:
            before = {**before, **extra}
        action = {"action": "a", "before": before, "after": None, "step": len(self.run["steps"]) + 1}
        self.run["steps"].append(action)
        self.run["decision_count"] += 1
        journal.write(self.out, self.run, "before")
        return action

    def finish(self, step, frame):
        step["after"] = {"image": f"{frame}.png", "frame": frame}
        step["visible_outcome"] = "The screen changed."
        self.run["frames_run"] = frame
        self.run["player_history"] = [{"action": "a", "visible_outcome": step["visible_outcome"]}]
        journal.write(self.out, self.run, "after")

    def test_keeps_pending_input_on_process_death(self):
        self.step({"screen_text": "OPEN"})
        self.assertEqual(journal.recover(self.out), self.run)
        with (self.out / journal.JOURNAL).open("ab") as file:
            file.write(b'{"event":"after","step":1,')
        self.assertEqual(journal.recover(self.out), self.run)
        self.assertEqual((self.out / journal.RECEIPT).read_bytes(), self.snapshot)

    def test_after_recovery_retains_last_frame_and_capped_history(self):
        a = self.step()
        self.finish(a, 12)
        b = self.step()
        self.finish(b, 24)
        data = (self.out / journal.JOURNAL).read_text()
        self.assertEqual(data.count('"image":"12.png"'), 1)
        self.assertEqual(journal.recover(self.out), self.run)
        self.run["status"] = "complete"
        self.run["checkpoint"] = {"digest": "some-digest"}
        journal.write(self.out, self.run, "final")
        self.assertFalse((self.out / journal.JOURNAL).exists())
        self.assertEqual(journal.recover(self.out), self.run)

    def test_complete_corrupt_entries_fail_instead_of_disappearing(self):
        self.step()
        with (self.out / journal.JOURNAL).open("ab") as file:
            file.write(b'{"event":"after","step":99}\n')
        with self.assertRaisesRegex(ValueError, "entry 3"):
            journal.recover(self.out)

    def test_crash_after_consultation_retains_measured_result(self):
        step = {"action": "down", "before": self.run["initial"], "after": None, "step": 1,
                "consultation": {"expected_delta": [0, 12]}}
        self.run["steps"].append(step)
        self.run["decision_count"] = 1
        journal.write(self.out, self.run, "before")
        step["consultation"].update(observed_delta=[0, 12], delta_matched=True)
        self.finish(step, 10)
        self.assertEqual(journal.recover(self.out), self.run)


if __name__ == "__main__":
    unittest.main()
