"""stale_check.py: each check has the 2026-12-13 failing example and an unaffected control."""
import contextlib
import datetime as dt
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stale_check as sc  # noqa: E402

NOW = dt.datetime(2026, 12, 13, 15, 30, tzinfo=dt.timezone.utc)


def ts(hours_ago):
    return (NOW - dt.timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")


class Tickets(unittest.TestCase):
    def state(self):
        return {"handoffs": {
            # The Codex D4 ticket that sat 40h with its owner silent.
            "fix-d4-spillway-surface-313d37a1": {"status": "claimed", "claimed_at": ts(40), "created_at": ts(41),
                                                 "claimed_by": "codex-d4-spillway", "to": "codex-d4-spillway"},
            "fresh": {"status": "open", "created_at": ts(1), "to": "claude-director"},
            "chatty": {"status": "claimed", "claimed_at": ts(5), "claimed_by": "claude-tester"},
            "done": {"status": "done", "created_at": ts(90), "to": "codex-x"},
            "human": {"status": "open", "created_at": ts(30), "to": "scawful"},
        }, "claims": []}

    def test_silent_claim_flagged_and_controls_pass(self):
        msgs = [{"from": "claude-tester", "timestamp": ts(0.5)},
                {"from": "codex-d4-spillway", "timestamp": ts(39)}]
        out = {f["subject"]: f for f in sc.check_tickets(self.state(), msgs, NOW, 2.0)}
        self.assertEqual(out["fix-d4-spillway-surface-313d37a1"]["severity"], "warn")
        self.assertGreaterEqual(out["fix-d4-spillway-surface-313d37a1"]["age_h"], 40)
        self.assertNotIn("fresh", out)      # younger than 2h
        self.assertNotIn("chatty", out)     # owner posted 30 minutes ago
        self.assertNotIn("done", out)
        self.assertTrue(out["human"]["human"])
        self.assertEqual(out["human"]["severity"], "info")

    def test_claims_dict_shape_from_oos_coord(self):
        # oos_coord.py stores claims as {"owner::scope": {...}}; iterating the dict crashed (AttributeError on str).
        state = {"handoffs": {}, "claims": {
            "claude-silent::lane a": {"owner": "claude-silent", "scope": "lane a", "claimed_at": ts(5)},
            "claude-chatty::lane b": {"owner": "claude-chatty", "scope": "lane b", "claimed_at": ts(5)},
            "claude-new::lane c": {"owner": "claude-new", "scope": "lane c", "claimed_at": ts(0.5)},
        }}
        msgs = [{"from": "claude-chatty", "timestamp": ts(0.2)}]
        out = sc.check_tickets(state, msgs, NOW, 2.0)
        self.assertEqual([f["owner"] for f in out], ["claude-silent"])
        # Legacy list shape still works.
        state["claims"] = list(state["claims"].values())
        self.assertEqual([f["owner"] for f in sc.check_tickets(state, msgs, NOW, 2.0)], ["claude-silent"])

    def test_owner_family_prefix_counts_as_post(self):
        msgs = [{"from": "codex-d4-spillway-2", "timestamp": ts(0.2)}]
        out = sc.check_tickets(self.state(), msgs, NOW, 2.0)
        self.assertNotIn("fix-d4-spillway-surface-313d37a1", [f["subject"] for f in out])

    def test_afs_compact_timestamp_parses(self):
        self.assertEqual(sc.parse_ts("20261114T17:34:17.581947+00:00").hour, 17)
        self.assertEqual(sc.parse_ts("2026-12-13T15:01:36Z").minute, 1)


class Heartbeat(unittest.TestCase):
    STUCK = [f"2026-12-13T{h:02d}:25:05+00:00 507f76aa Claude timer fe72b5cf still owns this hour. Mac recovery armed."
             for h in range(7, 14)] + ["2026-12-13T14:25:12+00:00 507f76aa Check needed · attachment process mismatch"]

    def test_morning_legacy_timer_streak_fails(self):
        out = sc.check_heartbeat(self.STUCK, [], NOW)
        streak = [f for f in out if f.get("streak")]
        self.assertEqual(streak[0]["severity"], "fail")
        self.assertEqual(streak[0]["streak"], 8)

    def test_dispatching_control_is_clean(self):
        ok = self.STUCK + ["2026-12-13T15:25:04+00:00 9de3063c Dispatched Oracle hourly 499200 UTC · index abcd1234"]
        self.assertEqual(sc.check_heartbeat(ok, [], NOW), [])

    def test_silence_and_relay_error(self):
        old = ["2026-12-13T12:25:04+00:00 9de3063c Dispatched Oracle hourly 499197 UTC · index abcd1234"]
        relay = ["2026-12-13T13:25:07+00:00 [('tester', 'Needs input'), ('director', 'ValueError')]"]
        out = sc.check_heartbeat(old, relay, NOW)
        self.assertTrue(any("silent" in f["detail"] for f in out))
        self.assertTrue(any(f["subject"] == "relay-goals:director" for f in out))
        # Relay row 373 format: exception text after the class name, either quote style.
        for line in ("2026-12-13T17:25:07+00:00 [('tester', 'Active'), ('director', 'ValueError: Finish the draft first.')]",
                     "2026-12-13T17:25:07+00:00 [('tester', 'Active'), ('director', \"ValueError: Claude's session has changed.\")]"):
            hits = [f for f in sc.check_heartbeat(old[-1:], [line], NOW) if f["subject"] == "relay-goals:director"]
            self.assertEqual(len(hits), 1, line)
            self.assertIn("ValueError: ", hits[0]["detail"])
        # Exception names that do not end in 'Error' (row 390 review follow-up 3).
        for err in ("TimeoutExpired", "BlockingIOError", "CalledProcessError: exit 2", "KeyboardInterrupt"):
            line = f"2026-12-13T17:25:07+00:00 [('tester', 'Active'), ('director', '{err}')]"
            hits = [f for f in sc.check_heartbeat(old[-1:], [line], NOW) if f["subject"] == "relay-goals:director"]
            self.assertEqual(len(hits), 1, err)
        for ok_state in ("Active", "Ready", "Goal met", "Needs input", "Waiting for quota", "Reply received"):
            line = f"2026-12-13T17:25:07+00:00 [('director', '{ok_state}')]"
            self.assertEqual([f for f in sc.check_heartbeat(old[-1:], [line], NOW)
                              if f["subject"].startswith("relay")], [], ok_state)
        healthy = ["2026-12-13T15:25:07+00:00 [('tester', 'Active'), ('director', 'Reply received')]"]
        self.assertEqual([f for f in sc.check_heartbeat(old[-1:], healthy, NOW) if f["subject"].startswith("relay")], [])


class Cartridge(unittest.TestCase):
    def test_record_vs_disk(self):
        with tempfile.TemporaryDirectory() as d:
            ed, pl = Path(d, "ed.sfc"), Path(d, "pl.sfc")
            ed.write_bytes(b"editable-new")
            pl.write_bytes(b"playable")
            sel = {"current": {"editable": str(ed), "editable_sha256": sc.sha256(ed),
                               "playable": str(pl), "playable_sha256": sc.sha256(pl)}}
            self.assertEqual(sc.check_cartridge(sel), [])          # control
            sel["current"]["editable_sha256"] = "0" * 64           # 4-day-old record
            out = sc.check_cartridge(sel)
            self.assertEqual([(f["subject"], f["severity"]) for f in out], [("editable", "fail")])


class Leases(unittest.TestCase):
    def test_expired_lease(self):
        leases = {"leases": [{"lane": "d4", "owner": "codex", "expires_at": ts(3)},
                             {"lane": "live", "owner": "claude", "expires_at": ts(-1)}]}
        out = sc.check_leases(leases, NOW)
        self.assertEqual([f["subject"] for f in out], ["d4"])


class Panes(unittest.TestCase):
    AGENTS = [{"sessionId": "9de3063c-dc9c-426d-88a2-80afbeddd226", "status": "idle", "waitingFor": None},
              {"sessionId": "27b25f18-4499-48c8-99ce-e5130aa7b562", "status": "busy", "waitingFor": None}]

    def inbox(self, agent):
        return [{"id": "m1", "from": "claude-x", "to": agent, "state": "unread"},
                {"id": "m2", "from": "claude-y", "to": "all", "state": "unread"}]

    def test_idle_director_with_unread_flagged_busy_tester_not(self):
        out = sc.check_panes({"oracle-director": "9de3063c", "oracle-tester": "27b25f18"}, self.AGENTS, self.inbox)
        self.assertEqual([f["subject"] for f in out], ["oracle-director"])
        self.assertEqual(out[0]["unread"], ["m1"])   # broadcasts do not count

    def test_blocked_question_and_missing_agent(self):
        agents = [dict(self.AGENTS[0], status="waiting", waitingFor="input needed")]
        out = sc.check_panes({"oracle-director": "9de3063c", "oracle-tester": "27b25f18"}, agents, lambda a: [])
        details = " | ".join(f["detail"] for f in out)
        self.assertIn("blocked: input needed", details)
        self.assertIn("no such Claude agent", details)


    def test_role_alias_counts(self):
        for role, pane, alias in (
            ("director", "oracle-director", "claude-oracle-year-end-director"),
            ("director", "oracle-director", "role-director"),
            ("tester", "oracle-tester", "role-tester"),
        ):
            with self.subTest(role=role, alias=alias):
                agent = dict(self.AGENTS[0])
                def inbox(a, target=alias):
                    if a == target:
                        return [{"id": "20261213T150136-23e94404", "from": "claude-fd292570", "to": a, "state": "unread"}]
                    return []
                out = sc.check_panes({pane: "9de3063c"}, [agent], inbox)
                unread = [f for f in out if f.get("unread")]
                self.assertEqual(unread[0]["unread"], ["20261213T150136-23e94404"])
                self.assertTrue(unread[0]["idle"])

    def test_busy_done_state_treated_as_idle_and_working_control_skipped(self):
        agents = [
            {"sessionId": "9de3063c-dc9c-426d-88a2-80afbeddd226", "status": "busy", "state": "done", "waitingFor": None},
            {"sessionId": "27b25f18-4499-48c8-99ce-e5130aa7b562", "status": "busy", "state": "working", "waitingFor": None},
        ]
        out = sc.check_panes({"oracle-director": "9de3063c", "oracle-tester": "27b25f18"}, agents, self.inbox)
        self.assertEqual([f["subject"] for f in out], ["oracle-director"])
        self.assertTrue(out[0]["idle"])
        self.assertIn("busy/done", out[0]["detail"])
        # Waiting on input with state=="done" must still refuse idle=True.
        blocked = [dict(agents[0], waitingFor="permission needed")]
        out_blocked = sc.check_panes({"oracle-director": "9de3063c"}, blocked, self.inbox)
        unread = [f for f in out_blocked if f.get("unread")]
        self.assertEqual(len(unread), 1)
        self.assertFalse(unread[0]["idle"])


class Swarm(unittest.TestCase):
    def test_dry_queue(self):
        dry = {"running": [], "eligible": [{"id": 346}], "target": 8}
        self.assertEqual(len(sc.check_swarm(dry)), 1)
        for waiting in (None, 1, 15):
            self.assertEqual(sc.check_swarm(dict(dry, admission={"waiting":waiting})), [])
        full = {"running": [1] * 8, "eligible": [], "target": 8}
        self.assertEqual(sc.check_swarm(full), [])
        stocked = {"running": [1] * 2, "eligible": [{"id": i} for i in range(6)], "target": 8}
        self.assertEqual(sc.check_swarm(stocked), [])

    def test_target_zero_reports_afs_missions_and_approvals_without_queue_warning(self):
        retired = {"running": [], "eligible": [], "target": 0, "admission": {"waiting": 2}}
        missions = [
            {"mission_id": "m_1", "title": "Release Integration", "status": "active"},
            {"mission_id": "m_2", "title": "D4 Zora Temple", "status": "active"},
            {"mission_id": "m_3", "title": "Finished Sprint", "status": "completed"},
        ]
        # Clean case: 2 active missions, 0 pending approvals -> info only, no QUEUE.md warn.
        out = sc.check_swarm(retired, missions=missions, approvals=[])
        self.assertEqual([(f["subject"], f["severity"]) for f in out], [("afs-missions", "info")])
        self.assertEqual(out[0]["active_missions"], ["m_1", "m_2"])
        self.assertEqual(out[0]["pending_approvals"], 0)
        self.assertIn("2 active AFS mission(s)", out[0]["detail"])
        self.assertNotIn("Finished Sprint", out[0]["detail"])
        # Pending approval case: adds a warn finding for afs-approvals.
        approvals = [{"request_id": "gate_abc", "agent": "director", "action": "publish_beta", "status": "pending"}]
        out_pending = sc.check_swarm(retired, missions=missions, approvals=approvals)
        self.assertEqual([(f["subject"], f["severity"]) for f in out_pending],
                         [("afs-missions", "info"), ("afs-approvals", "warn")])
        self.assertEqual(out_pending[1]["approvals"], ["gate_abc"])
        self.assertIn("gate_abc", out_pending[1]["detail"])


class Handoff(unittest.TestCase):
    def test_due_owner_without_rotation(self):
        old = "507f76aa-2fb2-42b4-a6d1-38bc85b033a0"
        status = {"agents": [
            {"session": old, "role": "director", "due": True, "why": "coordinator open 2.3 h", "rotation": None},
            {"session": "27b25f18-x", "role": "tester", "due": False, "rotation": None},        # control: not due
            {"session": "dec7db35-x", "role": "lane", "due": True, "rotation": None},           # lanes not tracked
            {"session": "da713ba0-x", "role": "tester", "due": True, "why": "3 compactions",
             "rotation": {"old": "da713ba0-x", "new": "27b25f18-x"}},                           # rotated already
        ]}
        out = sc.check_handoff(status)
        self.assertEqual([f["subject"] for f in out], ["director 507f76aa"])
        self.assertIn("relay-handoff rotate --session " + old, out[0]["detail"])


class Cli(unittest.TestCase):
    def test_only_rejects_unknown(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            sc.main(["--only", "nope"])


if __name__ == "__main__":
    unittest.main()
