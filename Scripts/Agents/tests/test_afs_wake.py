"""afs_wake.py: the 2026-12-13 idle-director example and its controls."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import afs_wake as w  # noqa: E402

DIRECTOR = "9de3063c-dc9c-426d-88a2-80afbeddd226"
TESTER = "27b25f18-4499-48c8-99ce-e5130aa7b562"
PANES = {"oracle-director": DIRECTOR[:8], "oracle-tester": TESTER[:8]}


def inbox(agent):
    return [{"id": f"m-{agent}", "from": "claude-compiler-source-drift", "to": agent, "state": "unread"}]


class Plan(unittest.TestCase):
    def test_idle_director_with_unread_is_woken_once(self):
        agents = [{"sessionId": DIRECTOR, "status": "idle", "waitingFor": None},
                  {"sessionId": TESTER, "status": "busy", "waitingFor": None}]
        wakes = w.plan(PANES, agents, inbox, set())
        self.assertEqual([x["role"] for x in wakes], ["director"])        # busy tester is left alone
        self.assertIn("m-claude-9de3063c", wakes[0]["ids"])
        self.assertIn("m-claude-oracle-year-end-director", wakes[0]["ids"])
        self.assertEqual(w.plan(PANES, agents, inbox, set(wakes[0]["ids"])), [])   # no repeat nudges

    def test_waiting_on_a_question_is_never_typed_into(self):
        agents = [{"sessionId": DIRECTOR, "status": "waiting", "waitingFor": "input needed"}]
        self.assertEqual(w.plan(PANES, agents, inbox, set()), [])

    def test_nothing_unread_control(self):
        agents = [{"sessionId": DIRECTOR, "status": "idle", "waitingFor": None}]
        self.assertEqual(w.plan(PANES, agents, lambda a: [], set()), [])

    def test_busy_done_state_wakes_on_role_aliases(self):
        agents = [
            {"sessionId": DIRECTOR, "status": "busy", "state": "done", "waitingFor": None},
            {"sessionId": TESTER, "status": "busy", "state": "done", "waitingFor": None},
        ]

        def alias_inbox(agent):
            if agent in ("role-director", "claude-oracle-year-end-director", "role-tester"):
                return [{"id": f"m-{agent}", "from": "coord", "to": agent, "state": "unread"}]
            return []

        wakes = {x["role"]: x for x in w.plan(PANES, agents, alias_inbox, set())}
        self.assertEqual(set(wakes), {"director", "tester"})
        self.assertEqual(set(wakes["director"]["ids"]), {"m-role-director", "m-claude-oracle-year-end-director"})
        self.assertEqual(wakes["tester"]["ids"], ["m-role-tester"])

    def test_busy_working_or_blocked_done_not_woken(self):
        agents = [
            {"sessionId": DIRECTOR, "status": "busy", "state": "working", "waitingFor": None},
            {"sessionId": TESTER, "status": "busy", "state": "done", "waitingFor": "input needed"},
        ]
        self.assertEqual(w.plan(PANES, agents, inbox, set()), [])


class Deliver(unittest.TestCase):
    def test_uses_relay_handoff_message(self):
        seen = {}

        def runner(args, **kw):
            seen["args"] = args
            return SimpleNamespace(stdout='{"state": "queued"}', stderr="")
        out = w.deliver({"session": DIRECTOR, "text": "hi"}, runner)
        self.assertEqual(out, {"state": "queued"})
        self.assertEqual(seen["args"][1:4], ["message", "--session", DIRECTOR])


if __name__ == "__main__":
    unittest.main()
