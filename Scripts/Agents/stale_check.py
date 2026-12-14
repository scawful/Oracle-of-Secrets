#!/usr/bin/env python3
"""Read-only stale-work checker for the Oracle agent fleet.

Flags the failure modes that let work sit unnoticed on 2026-12-13:
  tickets   open/claimed coord handoffs or claims older than --max-age with no AFS post
            from the owner in that window (a Codex D4 ticket sat 40h)
  leases    lane leases past expiry (lane_lease.expiry_reason)
  cartridge gameplay_cartridge.json `current` vs the editable/playable bytes on disk
  heartbeat heartbeat.log not dispatching (it logged "fe72b5cf still owns this hour"
            all morning) or silent for over 70 minutes; Relay queue errors
  panes     a background director/tester that is idle, done, or waiting with unread AFS
            messages addressed to it, or blocked on a question
  swarm     the agy swarm has free slots but no PLANNED QUEUE rows; when target == 0
            (QUEUE.md retired), reports active AFS missions and pending AFS approvals
  handoff   a director/tester past its handoff point (relay_handoff policy) with no rotation
            logged: 507f76aa wrote its pickup at 14:20Z but no successor was started

Writes nothing. Exit 0 = nothing flagged, 1 = findings, 2 = checker error.

  python3 Scripts/Agents/stale_check.py            # text report
  python3 Scripts/Agents/stale_check.py --json     # machine-readable
  python3 Scripts/Agents/stale_check.py --only heartbeat,cartridge
Hourly: heartbeat.py runs it and writes stale.txt / stale.json beside heartbeat.log.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
AFS_ROOT = HOME / ".context/projects/oracle-of-secrets"
SCRATCH = AFS_ROOT / "scratchpad"
DEFAULTS = {
    "coord_state": SCRATCH / "coord/state.json",
    "leases": SCRATCH / "leases.json",
    "cartridge": SCRATCH / "operations/gameplay_cartridge.json",
    "heartbeat_dir": HOME / "Library/Application Support/Oracle Claude",
    "afs": HOME / "src/runtime/afs/scripts/afs",
    "claude": HOME / ".local/bin/claude",
    "tmux": Path("/opt/homebrew/bin/tmux"),
    "swarm": HOME / "src/lab/relay/Scripts/relay_swarm.py",
    "repo": HOME / "src/hobby/oracle-of-secrets",
    "handoff": HOME / "Applications/Relay.app/Contents/Resources/relay_handoff.py",
}
PANES = {"oracle-director": "director", "oracle-tester": "tester"}
# Senders also address the standing roles by name (claude-fd292570 wrote to claude-oracle-year-end-director).
ROLE_ALIASES = {"director": ("role-director", "claude-oracle-year-end-director", "claude-director"),
                "tester": ("role-tester", "claude-oracle-private-beta-operator", "claude-oracle-tester", "claude-tester")}
# Recipients that only a human can answer: tickets addressed here wait on scawful, not an agent.
HUMAN = {"scawful", "user", "justin"}
DISPATCH_OK = ("Dispatched ", "Resumed and dispatched ", "Already dispatched")
CHECKS = ("tickets", "leases", "cartridge", "heartbeat", "panes", "swarm", "handoff")


def parse_ts(raw) -> dt.datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip().replace("Z", "+00:00")
    m = re.match(r"^(\d{8})T(\d{2}):?(\d{2}):?(\d{2})(.*)$", s)  # 20261213T150136 / 20261114T17:34:17
    if m:
        s = f"{m[1][:4]}-{m[1][4:6]}-{m[1][6:]}T{m[2]}:{m[3]}:{m[4]}{m[5]}"
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def hours(a: dt.datetime, b: dt.datetime) -> float:
    return round((a - b).total_seconds() / 3600, 1)


def family(agent: str) -> str:
    """Owner key for matching posts: 'codex-b101-01a26372-505a' and 'codex-b101-...' share a prefix."""
    return (agent or "").strip().lower()


def finding(check, severity, subject, detail, **extra):
    return dict(check=check, severity=severity, subject=subject, detail=detail, **extra)


# ---------------------------------------------------------------- inputs (overridable in tests)

def run(args, timeout=30):
    p = subprocess.run([str(a) for a in args], capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout


def load_messages(cfg) -> list[dict]:
    rc, out = run([cfg["afs"], "messages", "list", "--path", cfg["repo"], "--limit", "2000", "--json"], 60)
    if rc:
        raise RuntimeError(f"afs messages list rc {rc}")
    return json.loads(out or "[]")


def load_inbox(cfg, agent) -> list[dict]:
    rc, out = run([cfg["afs"], "messages", "list", "--path", cfg["repo"], "--to", agent,
                   "--limit", "500", "--json"], 60)
    return json.loads(out or "[]") if rc == 0 else []


def load_agents(cfg) -> list[dict]:
    rc, out = run([cfg["claude"], "agents", "--json"], 45)
    return json.loads(out or "[]") if rc == 0 else []


def load_panes(cfg) -> dict:
    rc, out = run([cfg["tmux"], "list-panes", "-a", "-F", "#S|#{pane_start_command}"])
    panes = {}
    for line in out.splitlines() if rc == 0 else []:
        name, _, start = line.partition("|")
        m = re.search(r"claude attach ([0-9a-f]{8})", start)
        if name in PANES and m:
            panes[name] = m[1]
    return panes


def load_swarm(cfg) -> dict | None:
    if not Path(cfg["swarm"]).is_file():
        return None
    rc, out = run(["/usr/bin/python3", cfg["swarm"], "status"], 60)
    return json.loads(out) if rc == 0 and out.strip().startswith("{") else None


def load_missions(cfg) -> list[dict]:
    rc, out = run([cfg["afs"], "mission", "list", "--path", cfg["repo"], "--json"], 60)
    if rc:
        raise RuntimeError(f"afs mission list rc {rc}")
    data = json.loads(out or "[]")
    return data if isinstance(data, list) else []


def load_approvals(cfg) -> list[dict]:
    rc, out = run([cfg["afs"], "approvals", "list", "--json"], 60)
    if rc:
        raise RuntimeError(f"afs approvals list rc {rc}")
    data = json.loads(out or "[]")
    return data if isinstance(data, list) else []


def load_handoff(cfg) -> dict | None:
    if not Path(cfg["handoff"]).is_file():
        return None
    rc, out = run(["/usr/bin/python3", "-I", "-B", cfg["handoff"], "status"], 60)
    return json.loads(out) if rc == 0 and out.strip().startswith("{") else None


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- checks

def last_posts(messages) -> dict[str, dt.datetime]:
    out: dict[str, dt.datetime] = {}
    for m in messages:
        who, t = family(m.get("from", "")), parse_ts(m.get("timestamp"))
        if who and t and (who not in out or t > out[who]):
            out[who] = t
    return out


def posted_since(owner: str, posts: dict, since: dt.datetime) -> bool:
    o = family(owner)
    if not o:
        return False
    for who, t in posts.items():
        if t >= since and (who == o or who.startswith(o + "-") or o.startswith(who + "-")):
            return True
    return False


def check_tickets(state: dict, messages: list[dict], now, max_age: float) -> list[dict]:
    posts = last_posts(messages)
    since = now - dt.timedelta(hours=max_age)
    out = []
    for tid, t in (state.get("handoffs") or {}).items():
        status = t.get("status")
        if status not in ("open", "claimed"):
            continue
        start = parse_ts(t.get("updated_at")) or parse_ts(t.get("claimed_at")) or parse_ts(t.get("created_at"))
        if not start or start > since:
            continue
        owner = t.get("claimed_by") if status == "claimed" else t.get("to")
        owner = (owner or "").removeprefix("to:")
        if posted_since(owner, posts, since):
            continue
        human = family(owner) in HUMAN
        out.append(finding("tickets", "info" if human else ("warn" if status == "claimed" else "info"),
                           tid, f"{status} {hours(now, start)}h, owner {owner or '?'} silent "
                           f"{'(waits on scawful)' if human else ''}".strip(),
                           age_h=hours(now, start), owner=owner, status=status, human=human))
    claims = state.get("claims") or {}
    # oos_coord stores claims as a dict keyed "owner::scope" (oos_coord.py:126,294); older files used a list.
    for c in (claims.values() if isinstance(claims, dict) else claims):
        if not isinstance(c, dict):
            continue
        start = parse_ts(c.get("claimed_at") or c.get("created_at"))
        owner = c.get("owner") or c.get("agent") or ""
        if start and start <= since and not posted_since(owner, posts, since):
            out.append(finding("tickets", "warn", c.get("id") or c.get("lane") or "claim",
                               f"claim {hours(now, start)}h, owner {owner} silent", age_h=hours(now, start),
                               owner=owner, status="claim", human=False))
    return sorted(out, key=lambda f: -f["age_h"])


def check_leases(leases: dict, now, reason=None) -> list[dict]:
    """Leases lane_lease.py would treat as dead (ttl or bound pid gone) but still registered."""
    if reason is None:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from lane_lease import expiry_reason as reason  # same rule the lease tool applies
    out = []
    for lease in leases.get("leases") or []:
        why = reason(lease, now)
        if why:
            out.append(finding("leases", "warn", lease.get("lane") or lease.get("id") or "lease",
                               f"{why} (owner {lease.get('owner', '?')}); still in leases.json"))
    return out


def check_cartridge(sel: dict, hasher=sha256) -> list[dict]:
    cur = sel.get("current") or {}
    out = []
    for role in ("editable", "playable"):
        path, want = cur.get(role), (cur.get(role + "_sha256") or "").lower()
        if not path or not want:
            out.append(finding("cartridge", "warn", role, "record has no path or sha256"))
            continue
        p = Path(path).expanduser()
        if not p.is_file():
            out.append(finding("cartridge", "fail", role, f"missing on disk: {p}"))
            continue
        got = hasher(p)
        if got != want:
            out.append(finding("cartridge", "fail", role,
                               f"record {want[:12]} != disk {got[:12]} ({p.name}); run promote_live_rom.py "
                               "reconcile or record the new bytes", record=want, disk=got))
    return out


def check_heartbeat(lines: list[str], relay_lines: list[str], now, max_silent_min=70) -> list[dict]:
    out = []
    rows = [l for l in lines if l.strip() and "Leak guard skipped" not in l]
    if not rows:
        return [finding("heartbeat", "fail", "heartbeat.log", "empty or missing")]
    last = rows[-1].split(" ", 2)
    t, result = parse_ts(last[0]), (last[2] if len(last) > 2 else "")
    if t and (now - t).total_seconds() > max_silent_min * 60:
        out.append(finding("heartbeat", "fail", "heartbeat.log",
                           f"silent for {hours(now, t)}h (last: {result[:80]})"))
    streak = 0
    for row in reversed(rows):
        res = (row.split(" ", 2) + ["", ""])[2]
        if res.startswith(DISPATCH_OK):
            break
        streak += 1
    if streak:
        out.append(finding("heartbeat", "fail" if streak >= 2 else "warn", "heartbeat.log",
                           f"{streak} run(s) without a dispatch; last: {result[:120]}", streak=streak))
    if relay_lines:
        tail = relay_lines[-1]
        # Error cells are the bare exception class name ('ValueError', 'TimeoutExpired') or,
        # after Relay QUEUE row 373, 'ValueError: <message>' (repr switches to double quotes
        # when the message holds a '). Healthy states are one capitalised word or a phrase
        # ('Active', 'Goal met'), so a CamelCase token with 2+ humps is an exception name.
        bad = [(who, err) for who, _q, err in re.findall(
            r"\('(\w+)', (['\"])((?:[A-Z][a-z]*){2,}(?:Error|Exception|Expired|Exit|Interrupt|Timeout|"
            r"Warning|Failure|Missing|Denied|Refused)?(?:: (?:(?!\2).)*)?|Queue check skipped(?:(?!\2).)*|"
            r"Relay queue check failed)\2\)", tail)]
        if "Queue check skipped" in tail or "Relay queue check failed" in tail:
            bad.append(("relay", tail.split(" ", 1)[-1][:80]))
        for who, err in bad:
            out.append(finding("heartbeat", "warn", f"relay-goals:{who}", f"Relay goal tick: {err}"))
    return out


def unread_direct(role: str, sid: str, inbox_for) -> list[dict]:
    """Unread messages addressed to this exact session or its role alias (not family or broadcasts)."""
    sid8 = sid[:8]
    ids = (f"claude-{sid8}", f"claude-{sid}", sid8, sid)
    seen, out = set(), []
    for agent in (f"claude-{sid8}",) + ROLE_ALIASES.get(role, ()):
        for m in inbox_for(agent):
            if m.get("state") == "unread" and m.get("to") in ids + (agent,) and m.get("id") not in seen:
                seen.add(m.get("id"))
                out.append(m)
    return sorted(out, key=lambda m: m.get("id") or "")


def check_panes(panes: dict, agents: list[dict], inbox_for) -> list[dict]:
    out = []
    by8 = {a.get("sessionId", "")[:8]: a for a in agents}
    for name, sid8 in panes.items():
        role = PANES[name]
        a = by8.get(sid8)
        if not a:
            out.append(finding("panes", "fail", name, f"tmux attaches {sid8} but no such Claude agent is running"))
            continue
        status, state, waiting = a.get("status"), a.get("state"), a.get("waitingFor")
        if waiting:
            out.append(finding("panes", "warn", name,
                               f"{role} {sid8} blocked: {waiting} (hourly delivery refuses until answered)"))
        is_idle = (status == "idle" or state == "done") and not waiting and state != "blocked"
        if status in ("idle", "waiting") or state == "done":
            unread = unread_direct(role, a.get("sessionId", ""), inbox_for)
            if unread:
                label = f"{status}/{state}" if (status == "busy" and state == "done") else (status or state or "idle")
                out.append(finding("panes", "warn", name,
                                   f"{role} {sid8} is {label} with {len(unread)} unread direct AFS message(s); "
                                   f"oldest {unread[0].get('id')} from {unread[0].get('from')}",
                                   unread=[m.get("id") for m in unread], session=a.get("sessionId"),
                                   role=role, idle=is_idle))
    for name in PANES:
        if name not in panes:
            out.append(finding("panes", "warn", name, "no tmux session attached to a Claude agent"))
    return out


def check_swarm(status: dict | None,
                missions: list[dict] | None = None,
                approvals: list[dict] | None = None) -> list[dict]:
    if not status:
        return []
    target = int(status.get("target") or 0)
    if target == 0:
        # QUEUE.md auto-refill is retired (target=0); surface AFS missions & approvals instead.
        out = []
        if missions is not None or approvals is not None:
            active = [m for m in (missions or []) if (m.get("status") or "").lower() == "active"]
            pending = [a for a in (approvals or []) if (a.get("status") or "pending").lower() == "pending"]
            titles = [m.get("title") or m.get("mission_id") or "?" for m in active]
            preview = ", ".join(titles[:3]) + (f" (+{len(titles) - 3} more)" if len(titles) > 3 else "")
            summary = (f"QUEUE.md retired (target=0); {len(active)} active AFS mission(s), "
                       f"{len(pending)} pending AFS approval(s)")
            if preview:
                summary += f": {preview}"
            out.append(finding("swarm", "info", "afs-missions", summary,
                               active_missions=[m.get("mission_id") for m in active],
                               active_count=len(active),
                               pending_approvals=len(pending)))
            if pending:
                items = [f"{a.get('request_id') or '?'} ({a.get('agent') or '?'}: {a.get('action') or '?'})"
                         for a in pending]
                detail = (f"{len(pending)} pending AFS approval(s): "
                          + ", ".join(items[:3])
                          + (f" (+{len(items) - 3} more)" if len(items) > 3 else "")
                          + " — run `afs approvals list`")
                out.append(finding("swarm", "warn", "afs-approvals", detail,
                                   approvals=[a.get("request_id") for a in pending]))
        return out
    if status.get("admission", {}).get("waiting", 0) != 0:
        # Relay reserves capacity for reviews. Empty slots are intentional.
        return []
    running, eligible = len(status.get("running") or []), len(status.get("eligible") or [])
    free = max(0, target - running)
    if free and eligible < free:
        return [finding("swarm", "warn", "QUEUE.md",
                        f"{running}/{target} agy workers running, {eligible} PLANNED row(s) eligible: "
                        f"check outstanding reviews first. Only add independently testable player issues")]
    return []


def check_handoff(status: dict | None) -> list[dict]:
    """Standing owners whose handoff is due under relay_handoff.policy but who never rotated out."""
    out = []
    for a in (status or {}).get("agents") or []:
        if a.get("role") not in ("director", "tester") or not a.get("due"):
            continue
        rot = a.get("rotation") or {}
        if rot.get("old") == a.get("session"):
            continue  # already rotated; retire() stops it after its turn
        out.append(finding("handoff", "warn", f"{a['role']} {a.get('session', '')[:8]}",
                           f"handoff due ({a.get('why')}) and no rotation logged: write a <=40-line pickup "
                           f"and run relay-handoff rotate --session {a.get('session')} --pickup NOTE"))
    return out


# ---------------------------------------------------------------- main

def gather(cfg, only, now, max_age) -> tuple[list[dict], list[str]]:
    findings, errors = [], []

    def guarded(name, fn):
        if only and name not in only:
            return
        try:
            findings.extend(fn())
        except Exception as e:  # noqa: BLE001 - report, never crash the hourly caller
            errors.append(f"{name}: {type(e).__name__}: {str(e)[:120]}")

    def read_json(key):
        return json.loads(Path(cfg[key]).read_text())

    def read_lines(path):
        p = Path(path)
        return p.read_text(errors="replace").splitlines()[-48:] if p.is_file() else []

    msgs: list[dict] = []
    if not only or "tickets" in only:
        try:
            msgs = load_messages(cfg)
        except Exception as e:  # noqa: BLE001
            errors.append(f"tickets: cannot read AFS messages ({e}); owners treated as silent")
    guarded("tickets", lambda: check_tickets(read_json("coord_state"), msgs, now, max_age))
    guarded("leases", lambda: check_leases(read_json("leases"), now))
    guarded("cartridge", lambda: check_cartridge(read_json("cartridge")))
    hb = Path(cfg["heartbeat_dir"])
    guarded("heartbeat", lambda: check_heartbeat(read_lines(hb / "heartbeat.log"),
                                                 read_lines(hb / "relay-goals.log"), now))
    guarded("panes", lambda: check_panes(load_panes(cfg), load_agents(cfg), lambda a: load_inbox(cfg, a)))
    def _check_swarm():
        sw = load_swarm(cfg)
        if sw and int(sw.get("target") or 0) == 0:
            return check_swarm(sw, missions=load_missions(cfg), approvals=load_approvals(cfg))
        return check_swarm(sw)

    guarded("swarm", _check_swarm)
    guarded("handoff", lambda: check_handoff(load_handoff(cfg)))
    return findings, errors


def render(findings, errors, now, limit) -> str:
    lines = [f"stale_check {now.isoformat(timespec='minutes')}"]
    if not findings and not errors:
        return lines[0] + ": nothing stale"
    for check in CHECKS:
        rows = [f for f in findings if f["check"] == check]
        if not rows:
            continue
        if check == "tickets":
            agent = [f for f in rows if not f.get("human")]
            human = [f for f in rows if f.get("human")]
            owners: dict[str, int] = {}
            for f in agent:
                owners[f["owner"] or "?"] = owners.get(f["owner"] or "?", 0) + 1
            top = ", ".join(f"{o} {n}" for o, n in sorted(owners.items(), key=lambda kv: -kv[1])[:6])
            lines.append(f"[tickets] {len(agent)} agent-owned silent >2h ({top}); {len(human)} wait on scawful")
            for f in [f for f in agent if f["status"] != "open"][:limit] + [f for f in agent if f["status"] == "open"][:limit]:
                lines.append(f"  {f['severity']:4} {f['subject']}: {f['detail']}")
            continue
        for f in rows[:limit]:
            lines.append(f"[{check}] {f['severity']:4} {f['subject']}: {f['detail']}")
        if len(rows) > limit:
            lines.append(f"[{check}] ... {len(rows) - limit} more (--json for all)")
    for e in errors:
        lines.append(f"[error] {e}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--only", default="", help="comma list of: " + ",".join(CHECKS))
    ap.add_argument("--max-age", type=float, default=2.0, help="hours before a silent ticket is stale")
    ap.add_argument("--limit", type=int, default=8, help="rows per check in the text report")
    ap.add_argument("--now", help="UTC ISO time (tests)")
    ap.add_argument("--out-json", help="also write the JSON report to this file (hourly caller)")
    for key in DEFAULTS:
        ap.add_argument("--" + key.replace("_", "-"), help=f"override {key} path")
    a = ap.parse_args(argv)
    cfg = {k: Path(getattr(a, k) or os.environ.get("OOS_STALE_" + k.upper()) or v) for k, v in DEFAULTS.items()}
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    if only - set(CHECKS):
        ap.error(f"unknown check(s): {', '.join(sorted(only - set(CHECKS)))}")
    now = parse_ts(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    try:
        findings, errors = gather(cfg, only, now, a.max_age)
    except Exception as e:  # noqa: BLE001
        print(f"stale_check: error {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    report = json.dumps({"now": now.isoformat(), "findings": findings, "errors": errors}, indent=2, default=str)
    if a.out_json:
        Path(a.out_json).write_text(report + "\n")
    if a.json:
        print(report)
    else:
        print(render(findings, errors, now, a.limit))
    flagged = [f for f in findings if f["severity"] in ("warn", "fail")]
    return 1 if flagged or errors else 0


if __name__ == "__main__":
    sys.exit(main())
