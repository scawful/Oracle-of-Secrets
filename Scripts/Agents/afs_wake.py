#!/usr/bin/env python3
"""Wake an idle background director/tester that has unread direct AFS messages.

AFS messages reach a Claude session only on its next turn, so an idle director or tester never
sees them (2026-12-13: someone had to `tmux send-keys` to wake both). This finds that case with
stale_check.py and delivers one short pointer through Relay's own `relay-handoff message`, which
types it when the session is idle and queues it as the next goal objective when busy.

Never touches a session that is waiting on a question (text would land in the question UI), and
nudges each message id once (state file). Dry run unless --send.

  python3 Scripts/Agents/afs_wake.py            # show who would be woken
  python3 Scripts/Agents/afs_wake.py --send     # deliver (30-minute Relay timer / hourly heartbeat)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stale_check as sc  # noqa: E402

STATE = Path.home() / ".local/state/oracle-afs-wake.json"
RELAY_HANDOFF = Path.home() / ".local/bin/relay-handoff"


def plan(panes: dict, agents: list[dict], inbox_for, nudged: set[str]) -> list[dict]:
    """One wake per idle role with unread direct messages not nudged before."""
    out = []
    for f in sc.check_panes(panes, agents, inbox_for):
        if not f.get("unread") or not f.get("idle"):
            continue  # busy sessions read AFS at their next turn; waiting ones are asking scawful something
        fresh = [m for m in f["unread"] if m not in nudged]
        if not fresh:
            continue
        sid8 = f["session"][:8]
        aliases = ", ".join(sc.ROLE_ALIASES.get(f["role"], ()))
        alias_hint = f" and role aliases ({aliases})" if aliases else " and the role alias inbox"
        text = (f"AFS: {len(fresh)} unread message(s) for you as {f['role']} (newest {fresh[-1]}). "
                f"Run `afs messages list --to claude-{sid8} --json`{alias_hint}, act on what you "
                f"own, then `afs messages ack` them. Sent by afs_wake.py.")
        out.append(dict(session=f["session"], role=f["role"], ids=fresh, text=text))
    return out


def deliver(wake: dict, runner=subprocess.run) -> dict:
    p = runner([str(RELAY_HANDOFF), "message", "--session", wake["session"], "--text", wake["text"]],
               capture_output=True, text=True, timeout=90)
    try:
        return json.loads(p.stdout or "{}")
    except ValueError:
        return {"error": (p.stdout or p.stderr or "no output")[:200]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--send", action="store_true", help="deliver; default is a dry run")
    ap.add_argument("--state", default=str(STATE))
    a = ap.parse_args(argv)
    cfg = dict(sc.DEFAULTS)
    state = Path(a.state)
    data = json.loads(state.read_text()) if state.is_file() else {"nudged": []}
    nudged = set(data.get("nudged", []))
    wakes = plan(sc.load_panes(cfg), sc.load_agents(cfg), lambda agent: sc.load_inbox(cfg, agent), nudged)
    if not wakes:
        print("afs_wake: nobody idle with unread direct messages")
        return 0
    rc = 0
    for w in wakes:
        if not a.send:
            print(f"afs_wake: would wake {w['role']} {w['session'][:8]}: {len(w['ids'])} message(s)")
            continue
        out = deliver(w)
        ok = not out.get("error")
        rc |= 0 if ok else 1
        print(f"afs_wake: {w['role']} {w['session'][:8]} -> {out}")
        if ok:
            nudged.update(w["ids"])
    if a.send:
        state.parent.mkdir(parents=True, exist_ok=True)
        data = {"nudged": sorted(nudged)[-500:], "updated": dt.datetime.now(dt.timezone.utc).isoformat()}
        state.write_text(json.dumps(data, indent=1) + "\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
