#!/usr/bin/env python3
"""Pre-walk dungeon reachability gate and live-write reachability diff.

Item 1: Gate a dungeon route spec (`Data/routes/<dungeon>.json`) against
`z3ed dungeon-path-audit --rooms <rooms> --format json` (or a pre-dumped JSON).
Fails when any gated leg is `unreachable`, missing a portal, or requires a
capability not held for that leg; also lists every `unreachable_portal` finding
for the dungeon's rooms.

Item 4: `--diff OLD NEW` compares two ROMs before a live write:
  - Dungeon: flags every portal pair whose `min_capability` got worse (or
    disappeared) and any newly introduced `unreachable_portal` findings.
  - Overworld: runs `z3ed overworld-map-diff` to find changed maps, then runs
    `z3ed overworld-walk` (both default and `--bushes`) on OLD vs NEW for each
    changed map and flags unattached entrances/exits/holes, lost component
    edges, item-to-item component splits, and shrunk entrance components.

Read-only tool: never writes to any ROM.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import vanilla_profile  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_Z3ED = Path(os.environ.get("Z3ED_BIN", "~/.local/yaze/dev/current/z3ed")).expanduser()
DEFAULT_ROUTES_DIR = REPO_ROOT / "Data" / "routes"

# Capability semantics from z3ed dungeon-path-audit:
#   foot        -> always easiest
#   feather     -> requires Roc's Feather
#   cart        -> requires minecart track
#   unreachable -> no path found
KNOWN_CAPABILITIES = frozenset({"foot", "feather", "cart", "unreachable"})


def normalize_hex(value: str | int) -> str:
    """Normalize a room/map hex identifier like 'bf', '0xbf', or 191 to '0xBF'."""
    if isinstance(value, int):
        return f"0x{value:02X}"
    s = str(value).strip()
    if s.startswith(("$", "0x", "0X")):
        s = s[1:] if s.startswith("$") else s[2:]
    num = int(s, 16)
    return f"0x{num:02X}"


def is_capability_worse(old_cap: str, new_cap: str) -> bool:
    """Return True if `new_cap` is strictly worse (or newly constrained) vs `old_cap`."""
    old_c = (old_cap or "unreachable").lower()
    new_c = (new_cap or "unreachable").lower()
    if old_c == new_c:
        return False
    if old_c == "unreachable":
        return False
    if new_c == "unreachable":
        return True
    if old_c == "foot":
        return True
    if new_c == "foot":
        return False
    # Transition between distinct non-foot capabilities (e.g. cart <-> feather)
    # introduces a new item requirement and is conservatively treated as worse.
    return True


def extract_z3ed_json(raw: str) -> dict[str, Any]:
    """Extract the JSON object from z3ed stdout (stripping any leading [INFO] lines)."""
    idx = raw.find("{")
    if idx < 0:
        raise ValueError(f"No JSON object found in z3ed output: {raw[:200]!r}")
    return json.loads(raw[idx:])


def run_z3ed_json(z3ed_bin: Path, args: Sequence[str], *, timeout: int = 120) -> dict[str, Any]:
    """Run a z3ed subcommand and parse its JSON payload."""
    cmd = [str(z3ed_bin), *args]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"z3ed failed (rc={proc.returncode}): {' '.join(cmd)}\n{detail[:500]}")
    try:
        return extract_z3ed_json(proc.stdout)
    except ValueError:
        # Some z3ed builds emit JSON on stdout/stderr mix; try stderr fallback.
        return extract_z3ed_json(proc.stderr)


def load_audit_doc(path: Path) -> dict[str, Any]:
    """Load a pre-dumped `z3ed dungeon-path-audit --format json` file."""
    raw = path.read_text(encoding="utf-8")
    return extract_z3ed_json(raw)


def _unwrap_audit(doc: dict[str, Any]) -> dict[str, Any]:
    if "Dungeon Path Audit" in doc and isinstance(doc["Dungeon Path Audit"], dict):
        return doc["Dungeon Path Audit"]
    return doc


def _canonical_pair_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def _portal_room_hex(portal_id: str) -> str | None:
    if ":" in portal_id:
        prefix = portal_id.split(":", 1)[0]
        try:
            return normalize_hex(prefix)
        except ValueError:
            return None
    return None


def _index_audit_pairs(audit: dict[str, Any]) -> tuple[
    dict[str, dict[tuple[str, str], dict[str, Any]]],
    dict[tuple[str, str], dict[str, Any]],
    set[str],
]:
    """Index intra-room pairs by room_hex, inter-room pairs, and present room hexes."""
    intra: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
    present_rooms: set[str] = set()
    for room in audit.get("rooms", []):
        rh = normalize_hex(room.get("room_id_hex", room.get("room_id", 0)))
        present_rooms.add(rh)
        rmap: dict[tuple[str, str], dict[str, Any]] = {}
        for pair in room.get("portal_pairs", []):
            key = _canonical_pair_key(pair["from_portal_id"], pair["to_portal_id"])
            rmap[key] = pair
        intra[rh] = rmap

    inter: dict[tuple[str, str], dict[str, Any]] = {}
    for pair in audit.get("inter_room_pairs", []):
        key = _canonical_pair_key(pair["from_portal_id"], pair["to_portal_id"])
        inter[key] = pair

    return intra, inter, present_rooms


def collect_unreachable_portal_findings(
    audit_doc: dict[str, Any],
    *,
    rooms_filter: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return all `unreachable_portal` findings from an audit doc, optionally filtered by room."""
    audit = _unwrap_audit(audit_doc)
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, Any]] = []

    def _add(finding: dict[str, Any]) -> None:
        if finding.get("code") != "unreachable_portal":
            return
        rh = normalize_hex(finding.get("room_id_hex", finding.get("room_id", 0)))
        if rooms_filter is not None and rh not in rooms_filter:
            return
        pid = str(finding.get("from_portal_id", ""))
        key = (rh, pid)
        if key in seen:
            return
        seen.add(key)
        out.append({
            "room": rh,
            "portal_id": pid,
            "location": finding.get("location", ""),
            "message": finding.get("message", ""),
        })

    for fn in audit.get("findings", []):
        _add(fn)
    for room in audit.get("rooms", []):
        for fn in room.get("findings", []):
            _add(fn)
    _annotate_locked_door_gates(out, audit)
    return out


# yaze door table: 0x1C Small Key Door, 0x1E Big Key Door. dungeon-path-audit
# treats a locked door as solid (it has no key capability), so the door itself
# and anything only reachable through it is reported `unreachable`. Intact
# vanilla rooms 0x0B/0x16/0x39/0x56/0x7D (door 0x1C) are flagged identically.
_LOCKED_DOOR_TYPES = ("0x1C", "0x1E")


def _annotate_locked_door_gates(findings: list[dict[str, Any]], audit: dict[str, Any]) -> None:
    """Add `gate` advisory: `locked_door` (the portal is one) or `behind_locked_door?`
    (non-door portal in a room that has a locked door). Advisory only; never changes pass/fail."""
    locked_by_room: dict[str, list[str]] = {}
    for room in audit.get("rooms", []):
        rh = normalize_hex(room.get("room_id_hex", room.get("room_id", 0)))
        for portal in room.get("portals", []):
            if portal.get("kind") == "door" and str(portal.get("door_type", "")).upper().replace("0X", "0x") in _LOCKED_DOOR_TYPES:
                locked_by_room.setdefault(rh, []).append(str(portal.get("id", "")))
    for f in findings:
        pid = f["portal_id"]
        if any(f":door_" in pid and pid.endswith(")") and f"_{t}(" in pid for t in _LOCKED_DOOR_TYPES):
            f["gate"] = "locked_door"
        elif f["room"] in locked_by_room and ":door_" not in pid:
            f["gate"] = "behind_locked_door?"
            f["locked_doors"] = locked_by_room[f["room"]]


def resolve_route_path(route_arg: str) -> Path:
    """Resolve a route file path or short dungeon name (e.g. 'd5_glacia')."""
    candidate = Path(route_arg)
    if candidate.is_file():
        return candidate
    if not route_arg.endswith(".json"):
        by_name = DEFAULT_ROUTES_DIR / f"{route_arg}.json"
        if by_name.is_file():
            return by_name
    by_exact = DEFAULT_ROUTES_DIR / route_arg
    if by_exact.is_file():
        return by_exact
    return candidate


def load_route_spec(path: Path) -> dict[str, Any]:
    """Load and lightly validate a Data/routes/<dungeon>.json specification."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if "legs" not in data or not isinstance(data["legs"], list):
        raise ValueError(f"Route spec {path} missing 'legs' list")
    return data


EDGE_RING_MARGIN = 3


def edge_ring_steps(witness_path: Sequence[dict[str, Any]] | None) -> int:
    """Count witness cells on the room's outer 2-cell ring away from both endpoints.

    z3ed dungeon-path-audit classes attr 0x00 cells on rows/cols 0-1 and 62-63
    as walkable, so a witness can run around a room outside its walls. In game,
    Link reaching the room edge triggers a transition, so such a witness is not
    a walkable path. Cells within EDGE_RING_MARGIN of the witness start/end
    (door approaches) are not counted.
    """
    if not witness_path:
        return 0
    first, last = witness_path[0], witness_path[-1]

    def _near(cell: dict[str, Any], end: dict[str, Any]) -> bool:
        return max(abs(int(cell["x"]) - int(end["x"])), abs(int(cell["y"]) - int(end["y"]))) <= EDGE_RING_MARGIN

    count = 0
    for cell in witness_path:
        x, y = int(cell.get("x", 32)), int(cell.get("y", 32))
        if not (x <= 1 or y <= 1 or x >= 62 or y >= 62):
            continue
        if _near(cell, first) or _near(cell, last):
            continue
        count += 1
    return count


def evaluate_route(
    route_spec: dict[str, Any],
    audit_doc: dict[str, Any],
    *,
    rooms_filter: set[str] | None = None,
    allow_partial: bool = False,
    allow_skips: bool = False,
    strict_findings: bool = False,
    vanilla: bool = False,
) -> dict[str, Any]:
    """Evaluate all legs in `route_spec` against `audit_doc`.

    Fails loudly on empty input: 0 evaluated legs, skipped legs without
    `allow_skips`, or (for leg-less specs such as `--vanilla --dungeon`) an
    audit with 0 rooms.
    """
    audit = _unwrap_audit(audit_doc)
    intra, inter, present_rooms = _index_audit_pairs(audit)
    allowed_caps = vanilla_profile.VANILLA_CAPABILITIES if vanilla else KNOWN_CAPABILITIES
    default_caps = [
        str(c).lower()
        for c in route_spec.get("default_capabilities", ["foot"])
        if str(c).lower() in allowed_caps
    ] or ["foot"]

    spec_rooms = {normalize_hex(r) for r in route_spec.get("rooms", [])}
    active_rooms = (spec_rooms & rooms_filter) if rooms_filter is not None else (spec_rooms or present_rooms)

    leg_results: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    advisories: list[dict[str, Any]] = []

    for idx, leg in enumerate(route_spec.get("legs", [])):
        leg_id = str(leg.get("id", f"leg_{idx}"))
        from_pid = str(leg["from"])
        to_pid = str(leg["to"])
        from_room = normalize_hex(leg["room"]) if "room" in leg else _portal_room_hex(from_pid)
        to_room = _portal_room_hex(to_pid) or from_room
        held_caps = [
            str(c).lower()
            for c in leg.get("capabilities", default_caps)
            if str(c).lower() in allowed_caps
        ] or ["foot"]
        advisory = bool(leg.get("advisory", False))
        note = str(leg.get("note", ""))
        known_issue = str(leg.get("known_issue", ""))

        if rooms_filter is not None:
            leg_rooms = {r for r in (from_room, to_room) if r is not None}
            if not (leg_rooms & rooms_filter):
                continue

        if allow_partial and from_room is not None and from_room not in present_rooms:
            leg_results.append({
                "id": leg_id,
                "room": from_room,
                "from": from_pid,
                "to": to_pid,
                "held_capabilities": held_caps,
                "min_capability": None,
                "status": "skipped_missing_room",
                "advisory": advisory,
                "note": note,
            })
            continue

        key = _canonical_pair_key(from_pid, to_pid)
        pair: dict[str, Any] | None = None
        if from_room == to_room and from_room in intra:
            pair = intra[from_room].get(key)
        if pair is None:
            pair = inter.get(key)

        if pair is None:
            min_cap = None
            status = "missing_portal"
            reason = f"portal pair not found in room {from_room}"
        else:
            min_cap = str(pair.get("min_capability", "unreachable")).lower()
            if min_cap == "unreachable":
                status = "unreachable"
                reason = "pair is unreachable"
            elif min_cap not in held_caps:
                status = "insufficient_capability"
                reason = f"requires '{min_cap}', held={held_caps}"
            else:
                status = "pass"
                reason = f"ok ({min_cap})"
        edge_steps = edge_ring_steps(pair.get("witness_path")) if pair is not None else 0

        entry = {
            "id": leg_id,
            "room": from_room,
            "from": from_pid,
            "to": to_pid,
            "held_capabilities": held_caps,
            "min_capability": min_cap,
            "status": status,
            "advisory": advisory,
            "reason": reason,
            "note": note,
            "known_issue": known_issue,
            "edge_ring_steps": edge_steps,
        }
        leg_results.append(entry)
        if status != "pass":
            if advisory:
                advisories.append(entry)
            else:
                failures.append(entry)

    findings = collect_unreachable_portal_findings(audit_doc, rooms_filter=active_rooms)
    rooms_checked = sorted(present_rooms & active_rooms) if active_rooms else sorted(present_rooms)
    skipped = [leg for leg in leg_results if leg["status"] == "skipped_missing_room"]
    evaluated = len(leg_results) - len(skipped)
    leg_less_spec = not route_spec.get("legs")
    coverage_errors: list[str] = []
    if leg_less_spec:
        # `--vanilla --dungeon X` builds a spec with no legs: the audit's
        # unreachable-portal findings are the only signal, so they are strict.
        strict_findings = True
        if not rooms_checked:
            coverage_errors.append("audit decoded 0 rooms for a spec with no legs")
    elif evaluated == 0:
        coverage_errors.append(
            f"0 legs evaluated ({len(skipped)} skipped, "
            f"{len(route_spec.get('legs', [])) - len(leg_results)} filtered out)"
        )
    if skipped and not allow_skips:
        coverage_errors.append(f"{len(skipped)} leg(s) skipped; pass --allow-skips to accept")
    passed = (
        (len(failures) == 0)
        and (not strict_findings or len(findings) == 0)
        and not coverage_errors
    )

    return {
        "mode": "route",
        "profile": "vanilla" if vanilla else "oracle",
        "dungeon": route_spec.get("dungeon", ""),
        "name": route_spec.get("name", ""),
        "rooms_checked": rooms_checked,
        "legs_evaluated": evaluated,
        "legs_skipped": len(skipped),
        "coverage_errors": coverage_errors,
        "failures": failures,
        "advisories": advisories,
        "edge_ring_legs": [
            leg for leg in leg_results
            if leg["status"] == "pass" and leg.get("edge_ring_steps", 0) > 0
        ],
        "unreachable_portals": findings,
        "legs": leg_results,
        "passed": passed,
    }


def diff_dungeon_audits(
    old_doc: dict[str, Any],
    new_doc: dict[str, Any],
    *,
    rooms_filter: set[str] | None = None,
) -> dict[str, Any]:
    """Compare two dungeon-path-audit JSON docs and flag capability regressions."""
    old_audit = _unwrap_audit(old_doc)
    new_audit = _unwrap_audit(new_doc)
    old_intra, old_inter, old_rooms = _index_audit_pairs(old_audit)
    new_intra, new_inter, new_rooms = _index_audit_pairs(new_audit)

    regressions: list[dict[str, Any]] = []
    improvements: list[dict[str, Any]] = []

    rooms_to_check = sorted(old_rooms & new_rooms)
    if rooms_filter is not None:
        rooms_to_check = [r for r in rooms_to_check if r in rooms_filter]

    # A room that the OLD audit decoded but the NEW audit lost is a regression,
    # never a silent skip (an empty NEW audit must not PASS).
    for rh in sorted(old_rooms - new_rooms):
        if rooms_filter is not None and rh not in rooms_filter:
            continue
        regressions.append({
            "kind": "room_missing",
            "room": rh,
            "from": "",
            "to": "",
            "old_capability": "present",
            "new_capability": "missing",
        })

    for rh in rooms_to_check:
        for key, old_pair in old_intra.get(rh, {}).items():
            old_cap = str(old_pair.get("min_capability", "unreachable")).lower()
            new_pair = new_intra.get(rh, {}).get(key)
            if new_pair is None:
                if old_cap != "unreachable":
                    regressions.append({
                        "kind": "pair_missing",
                        "room": rh,
                        "from": key[0],
                        "to": key[1],
                        "old_capability": old_cap,
                        "new_capability": "missing",
                    })
                continue
            new_cap = str(new_pair.get("min_capability", "unreachable")).lower()
            if is_capability_worse(old_cap, new_cap):
                regressions.append({
                    "kind": "capability_regressed",
                    "room": rh,
                    "from": key[0],
                    "to": key[1],
                    "old_capability": old_cap,
                    "new_capability": new_cap,
                })
            elif is_capability_worse(new_cap, old_cap):
                improvements.append({
                    "room": rh,
                    "from": key[0],
                    "to": key[1],
                    "old_capability": old_cap,
                    "new_capability": new_cap,
                })

    for key, old_pair in old_inter.items():
        old_cap = str(old_pair.get("min_capability", "unreachable")).lower()
        new_pair = new_inter.get(key)
        if new_pair is None:
            if old_cap != "unreachable":
                regressions.append({
                    "kind": "inter_room_pair_missing",
                    "room": f"{old_pair.get('from_room_id_hex', '')}->{old_pair.get('to_room_id_hex', '')}",
                    "from": key[0],
                    "to": key[1],
                    "old_capability": old_cap,
                    "new_capability": "missing",
                })
            continue
        new_cap = str(new_pair.get("min_capability", "unreachable")).lower()
        if is_capability_worse(old_cap, new_cap):
            regressions.append({
                "kind": "inter_room_capability_regressed",
                "room": f"{old_pair.get('from_room_id_hex', '')}->{old_pair.get('to_room_id_hex', '')}",
                "from": key[0],
                "to": key[1],
                "old_capability": old_cap,
                "new_capability": new_cap,
            })

    old_unreach = {
        (f["room"], f["portal_id"])
        for f in collect_unreachable_portal_findings(old_doc, rooms_filter=rooms_filter)
    }
    new_unreach_list = collect_unreachable_portal_findings(new_doc, rooms_filter=rooms_filter)
    new_unreachable_portals = [
        f for f in new_unreach_list if (f["room"], f["portal_id"]) not in old_unreach
    ]

    return {
        "rooms_compared": len(rooms_to_check),
        "regressions": regressions,
        "improvements": improvements,
        "new_unreachable_portals": new_unreachable_portals,
    }


def _edge_directions(edges: Iterable[str]) -> set[str]:
    dirs: set[str] = set()
    for e in edges:
        if ":" in e:
            dirs.add(e.split(":", 1)[0])
        elif e:
            dirs.add(e)
    return dirs


def _item_key(item: dict[str, Any]) -> str:
    kind = str(item.get("kind", "item"))
    name = str(item.get("name", ""))
    target = str(item.get("target", ""))
    label = name if name.startswith(f"{kind}:") else f"{kind}:{name}"
    return f"{label}->{target}" if target else label


def diff_overworld_walks(
    old_walk: dict[str, Any],
    new_walk: dict[str, Any],
    *,
    map_hex: str | None = None,
    mode_label: str = "default",
) -> list[dict[str, Any]]:
    """Compare two `z3ed overworld-walk --format=json` payloads for one map.

    Flags:
      - `item_unattached`: an entrance/exit/hole lost all walkable components.
      - `item_lost_edge`: an entrance/exit/hole's component lost a screen edge.
      - `item_component_split`: two items that shared a component no longer do.
      - `map_lost_edge`: a screen edge direction disappeared from the map's components.
      - `item_component_shrunk`: an entrance/exit/hole's component lost walkable cells
        (catches 1-tile8 narrowing such as decor tile 0x06E0 on a 16px trail).
    """
    mhex = map_hex or normalize_hex(new_walk.get("map", old_walk.get("map", "0x00")))
    old_comps = {str(c["id"]): c for c in old_walk.get("components", [])}
    new_comps = {str(c["id"]): c for c in new_walk.get("components", [])}

    old_items = {_item_key(it): it for it in old_walk.get("items", [])}
    new_items = {_item_key(it): it for it in new_walk.get("items", [])}

    regressions: list[dict[str, Any]] = []

    def _item_edges(item: dict[str, Any], comps: dict[str, dict[str, Any]]) -> set[str]:
        edges: set[str] = set()
        for cid in item.get("components", []):
            comp = comps.get(str(cid))
            if comp:
                edges.update(comp.get("edges", []))
        return edges

    # 1. Per-item checks (unattached, lost edge, shrunk component)
    for ikey, old_it in sorted(old_items.items()):
        old_cids = [str(c) for c in old_it.get("components", [])]
        new_it = new_items.get(ikey)
        if new_it is None:
            if old_cids:
                regressions.append({
                    "kind": "item_missing",
                    "map": mhex,
                    "walk_mode": mode_label,
                    "item": ikey,
                    "detail": "item present in OLD walk is missing in NEW walk",
                })
            continue

        new_cids = [str(c) for c in new_it.get("components", [])]
        if old_cids and not new_cids:
            regressions.append({
                "kind": "item_unattached",
                "map": mhex,
                "walk_mode": mode_label,
                "item": ikey,
                "detail": f"lost all walkable components (was {old_cids})",
            })
            continue

        old_edges = _edge_directions(_item_edges(old_it, old_comps))
        new_edges = _edge_directions(_item_edges(new_it, new_comps))
        lost_edges = sorted(old_edges - new_edges)
        if lost_edges:
            regressions.append({
                "kind": "item_lost_edge",
                "map": mhex,
                "walk_mode": mode_label,
                "item": ikey,
                "lost_edges": lost_edges,
                "detail": f"component lost edge direction(s) {lost_edges}",
            })

        old_cells = int(old_it.get("component_cells", 0))
        new_cells = int(new_it.get("component_cells", 0))
        if old_cells > 0 and new_cells < old_cells:
            regressions.append({
                "kind": "item_component_shrunk",
                "map": mhex,
                "walk_mode": mode_label,
                "item": ikey,
                "old_cells": old_cells,
                "new_cells": new_cells,
                "delta": new_cells - old_cells,
                "detail": f"walkable component shrunk {old_cells} -> {new_cells} cells ({new_cells - old_cells:+d})",
            })

    # 2. Item-to-item component splits
    common_keys = sorted(set(old_items) & set(new_items))
    for i in range(len(common_keys)):
        for j in range(i + 1, len(common_keys)):
            ka, kb = common_keys[i], common_keys[j]
            old_shared = set(str(c) for c in old_items[ka].get("components", [])) & set(
                str(c) for c in old_items[kb].get("components", [])
            )
            new_shared = set(str(c) for c in new_items[ka].get("components", [])) & set(
                str(c) for c in new_items[kb].get("components", [])
            )
            if old_shared and not new_shared:
                regressions.append({
                    "kind": "item_component_split",
                    "map": mhex,
                    "walk_mode": mode_label,
                    "item_a": ka,
                    "item_b": kb,
                    "detail": f"{ka} and {kb} no longer share a walkable component",
                })

    # 3. Map-level edge direction loss across listed components
    old_map_edges = _edge_directions(
        e for c in old_walk.get("components", []) for e in c.get("edges", [])
    )
    new_map_edges = _edge_directions(
        e for c in new_walk.get("components", []) for e in c.get("edges", [])
    )
    lost_map_edges = sorted(old_map_edges - new_map_edges)
    if lost_map_edges:
        regressions.append({
            "kind": "map_lost_edge",
            "map": mhex,
            "walk_mode": mode_label,
            "lost_edges": lost_map_edges,
            "detail": f"map lost component edge direction(s) {lost_map_edges}",
        })

    return regressions


def run_diff(
    old_rom: Path,
    new_rom: Path,
    *,
    z3ed_bin: Path = DEFAULT_Z3ED,
    rooms: Sequence[str] | None = None,
    maps: Sequence[str] | None = None,
    skip_dungeon: bool = False,
    skip_overworld: bool = False,
) -> dict[str, Any]:
    """Run full live-write reachability diff between OLD and NEW ROM copies."""
    dungeon_result: dict[str, Any] = {
        "skipped": skip_dungeon,
        "rooms_compared": 0,
        "regressions": [],
        "improvements": [],
        "new_unreachable_portals": [],
    }
    if not skip_dungeon:
        room_args = ["--rooms", ",".join(normalize_hex(r) for r in rooms)] if rooms else ["--all"]
        old_doc = run_z3ed_json(z3ed_bin, ["dungeon-path-audit", f"--rom={old_rom}", *room_args, "--format", "json"])
        new_doc = run_z3ed_json(z3ed_bin, ["dungeon-path-audit", f"--rom={new_rom}", *room_args, "--format", "json"])
        dungeon_result = diff_dungeon_audits(old_doc, new_doc)
        dungeon_result["skipped"] = False

    overworld_result: dict[str, Any] = {
        "skipped": skip_overworld,
        "changed_maps": [],
        "regressions": [],
        "map_changes": {},
    }
    if not skip_overworld:
        if maps:
            changed_maps = [normalize_hex(m) for m in maps]
        else:
            ow_diff = run_z3ed_json(
                z3ed_bin,
                [
                    "overworld-map-diff",
                    f"--rom={new_rom}",
                    f"--baseline={old_rom}",
                    "--all",
                    "--format=json",
                ],
            )
            changed_maps = [normalize_hex(m) for m in ow_diff.get("changed_maps", [])]

        overworld_result["changed_maps"] = changed_maps
        ow_regressions: list[dict[str, Any]] = []
        for mhex in changed_maps:
            map_arg = mhex[2:]  # z3ed overworld-walk accepts hex without 0x or with 0x
            for bushes, label in ((False, "default"), (True, "bushes")):
                extra = ["--bushes"] if bushes else []
                old_walk = run_z3ed_json(
                    z3ed_bin,
                    ["overworld-walk", f"--rom={old_rom}", f"--map={map_arg}", *extra, "--format=json"],
                )
                new_walk = run_z3ed_json(
                    z3ed_bin,
                    ["overworld-walk", f"--rom={new_rom}", f"--map={map_arg}", *extra, "--format=json"],
                )
                ow_regressions.extend(
                    diff_overworld_walks(old_walk, new_walk, map_hex=mhex, mode_label=label)
                )
        overworld_result["regressions"] = ow_regressions

    coverage_errors: list[str] = []
    if not skip_dungeon and dungeon_result["rooms_compared"] == 0:
        coverage_errors.append("dungeon diff compared 0 rooms")
    passed = (
        len(dungeon_result["regressions"]) == 0
        and len(dungeon_result["new_unreachable_portals"]) == 0
        and len(overworld_result["regressions"]) == 0
        and not coverage_errors
    )

    return {
        "mode": "diff",
        "old_rom": str(old_rom),
        "new_rom": str(new_rom),
        "dungeon": dungeon_result,
        "overworld": overworld_result,
        "coverage_errors": coverage_errors,
        "passed": passed,
    }


def _format_route_text(result: dict[str, Any]) -> str:
    status = "PASS" if result["passed"] else "FAIL"
    lines = [
        f"prewalk [{status}] {result['dungeon']} {result['name']} "
        f"(legs={result['legs_evaluated']}, failures={len(result['failures'])}, "
        f"advisories={len(result['advisories'])}, unreachable_portals={len(result['unreachable_portals'])})"
    ]
    for err in result.get("coverage_errors", []):
        lines.append(f"  FAIL  [coverage] {err}")
    for leg in result["failures"]:
        lines.append(
            f"  FAIL  [{leg['id']}] {leg['from']} -> {leg['to']}: {leg['reason']}"
            + (f" [known: {leg['known_issue']}]" if leg.get("known_issue") else "")
        )
    for leg in result["advisories"]:
        lines.append(
            f"  WARN  [{leg['id']}] {leg['from']} -> {leg['to']}: {leg['reason']}"
            + (f" ({leg['note']})" if leg["note"] else "")
        )
    for leg in result.get("edge_ring_legs", []):
        lines.append(
            f"  NOTE  [{leg['id']}] passes on a witness with {leg['edge_ring_steps']} room-edge "
            "cell(s) (z3ed edge-ring walk; not proof the leg is walkable)"
        )
    if result["unreachable_portals"]:
        lines.append("  Unreachable portals in dungeon rooms:")
        for f in result["unreachable_portals"]:
            gate = f" [gate: {f['gate']}; audit has no key capability]" if f.get("gate") else ""
            lines.append(f"    - {f['room']} {f['portal_id']}: {f['message']}{gate}")
    return "\n".join(lines)


def _format_diff_text(result: dict[str, Any]) -> str:
    status = "PASS" if result["passed"] else "FAIL"
    d = result["dungeon"]
    ow = result["overworld"]
    lines = [
        f"prewalk --diff [{status}] "
        f"dungeon_regressions={len(d['regressions'])} "
        f"new_unreachable_portals={len(d['new_unreachable_portals'])} "
        f"ow_changed_maps={len(ow['changed_maps'])} "
        f"ow_regressions={len(ow['regressions'])}"
    ]
    for err in result.get("coverage_errors", []):
        lines.append(f"  FAIL  [coverage] {err}")
    for reg in d["regressions"]:
        lines.append(
            f"  DUNGEON FAIL [{reg['kind']}] {reg['room']}: {reg['from']} -> {reg['to']} "
            f"({reg['old_capability']} -> {reg['new_capability']})"
        )
    for f in d["new_unreachable_portals"]:
        lines.append(f"  DUNGEON FAIL [new_unreachable_portal] {f['room']} {f['portal_id']}: {f['message']}")
    for reg in ow["regressions"]:
        lines.append(
            f"  OVERWORLD FAIL [{reg['kind']}] map {reg['map']} ({reg['walk_mode']}): "
            f"{reg.get('item', '')} {reg['detail']}".strip()
        )
    return "\n".join(lines)


def _parse_hex_list(raw: str | None) -> list[str] | None:
    if not raw:
        return None
    return [normalize_hex(tok) for tok in raw.split(",") if tok.strip()]


def _run_route(
    args: argparse.Namespace,
    route_path: Path,
    spec: dict[str, Any],
    rooms_list: list[str] | None,
    rooms_filter: set[str] | None,
) -> dict[str, Any]:
    if args.audit_json:
        audit_doc = load_audit_doc(args.audit_json)
    else:
        target_rooms = rooms_list or [normalize_hex(r) for r in spec.get("rooms", [])]
        if not target_rooms:
            raise ValueError(f"Route spec {route_path} has no rooms listed")
        audit_doc = run_z3ed_json(
            args.z3ed,
            [
                "dungeon-path-audit",
                f"--rom={args.rom}",
                "--rooms",
                ",".join(target_rooms),
                "--format",
                "json",
            ],
        )
    return evaluate_route(
        spec,
        audit_doc,
        rooms_filter=rooms_filter,
        allow_partial=args.partial,
        allow_skips=args.allow_skips,
        strict_findings=args.strict_findings,
        vanilla=args.vanilla,
    )


def inspect_tile(args, room: str, x: int, y: int) -> dict:
    """Read the saved room at the reported foot tile. Bounds are candidate objects."""
    common = [f"--rom={args.rom}", f"--room={room}", "--format=json"]
    project = [f"--project-context={args.project_context}"] if args.project_context else []
    digest = hashlib.sha256(args.rom.read_bytes()).hexdigest()
    desc = run_z3ed_json(args.z3ed, ["dungeon-describe-room", *common, *project, "--include-objects"])
    geometry = run_z3ed_json(args.z3ed, ["dungeon-object-extents", *common])["Dungeon Object Extents"]
    grid = run_z3ed_json(args.z3ed, ["dungeon-tile-types", *common, *project, "--layer=both"])
    objects = {int(obj["stream_index"]): obj for obj in desc["objects"]}
    candidates = []
    for rect in geometry["objects"]:
        if rect["x"] <= x < rect["x"] + rect["w"] and rect["y"] <= y < rect["y"] + rect["h"]:
            obj = objects[rect["index"]]
            if int(obj["object_id"], 16) != rect["id"]:
                raise ValueError("z3ed object streams disagree at the inspected tile")
            candidates.append({"id": obj["object_id"], "catalog_name": obj["name"], "layer": rect["layer"],
                               "anchor": [obj["x"], obj["y"]], "size": obj["size"], "index": rect["index"]})
    doors = []
    pixel_x, pixel_y = 8 * x, 8 * y
    for door in desc["doors"]:
        bounds = door.get("bounds_px") or {}
        if ("x" in bounds and bounds["x"] <= pixel_x < bounds["x"] + bounds["width"]
                and bounds["y"] <= pixel_y < bounds["y"] + bounds["height"]):
            doors.append(door)
    ids = {int(obj["id"], 16) for obj in candidates}
    handlers = []
    if 0xF98 in ids:
        handlers.append("Oracle Key Block: face up or down with a small key ($7EF36F). "
                        "Dungeons/d3_prison_checkpoint.asm also checks capture state in $65.")
    if 0xFB1 in ids:
        handlers.append("Oracle big chest: Treasure Key (Compass bit), Dungeons/keyblock.asm "
                        "at $01EC19 calls OOSD_BigChestKeyCheck_Long (keyless in Wind Tribe Tower $00F7/$012E/"
                        "$013B/$013F, else OOSD_CheckCompass_Long). Check the compiled cartridge.")
    if hashlib.sha256(args.rom.read_bytes()).hexdigest() != digest:
        raise ValueError("ROM changed during inspection")
    return {"room": room, "room_name": desc["room_name"], "tile8": [x, y], "rom_sha256": digest, "project": str(args.project_context or ""),
            "reported_approach": args.approach, "reported_inventory": args.inventory,
            "room_header": desc["properties"], "object_bounds_at_tile": candidates,
            "doors_at_tile": doors, "room_chests": desc["chests"], "oracle_source_handlers": handlers,
            "load_state": grid["load_state"], "collision_model": grid["model"],
            "tile_types_replayed": grid["tile_types_replayed"], "tile_type_source": grid["custom_tile_types"],
            "collision": {layer["map"]: layer["rows"][y].split()[x] for layer in grid["layers"]},
            "limit": "Static bounds can overlap. Saved flags, runtime door state, Link's footprint "
                     "and Oracle handler execution require a recording of this approach. Chest names carry "
                     "their catalog source. Verify Oracle rewards by receipt ID on the compiled cartridge."}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", help="Route spec path or name (e.g. Data/routes/d5_glacia.json or d5_glacia), or 'all' for every Data/routes spec")
    parser.add_argument("--rom", type=Path, help="Path to ROM copy for route check")
    parser.add_argument("--audit-json", type=Path, help="Pre-dumped z3ed dungeon-path-audit JSON file")
    parser.add_argument("--diff", nargs=2, metavar=("OLD_ROM", "NEW_ROM"), help="Diff OLD_ROM vs NEW_ROM")
    parser.add_argument("--rooms", help="Comma-separated hex room filter (e.g. 0xBF,0xCE)")
    parser.add_argument("--maps", help="Comma-separated hex map filter for --diff overworld check")
    parser.add_argument("--partial", action="store_true", help="Skip legs whose room is absent from --audit-json")
    parser.add_argument("--allow-skips", action="store_true", help="With --partial, accept skipped legs instead of failing")
    parser.add_argument("--strict-findings", action="store_true", help="Also fail on any unreachable_portal finding")
    parser.add_argument("--skip-dungeon", action="store_true", help="Skip dungeon audit during --diff")
    parser.add_argument("--skip-overworld", action="store_true", help="Skip overworld walk during --diff")
    parser.add_argument("--z3ed", type=Path, default=DEFAULT_Z3ED, help=f"Path to z3ed binary (default: {DEFAULT_Z3ED})")
    parser.add_argument("--vanilla", action="store_true", help="Vanilla ALTTP profile (foot-only capabilities; no Roc's Feather or minecarts)")
    parser.add_argument("--dungeon", help="Vanilla dungeon stop ID (e.g. EP, IP, TR) when using --vanilla without --route")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="Output format")
    parser.add_argument("--inspect", nargs=3, metavar=("ROOM_HEX", "TILE_X", "TILE_Y"),
                        help="Inspect an Oracle obstruction at a room-local 8px foot tile")
    parser.add_argument("--project-context", type=Path, help="Yaze project for tile inspection")
    parser.add_argument("--approach", help="Observed direction of travel for --inspect")
    parser.add_argument("--inventory", help="Observed equipment and key state for --inspect")
    args = parser.parse_args(argv)

    rooms_list = _parse_hex_list(args.rooms)
    rooms_filter = set(rooms_list) if rooms_list else None

    try:
        if args.inspect:
            if not args.rom or args.diff or args.audit_json or args.route or args.vanilla:
                parser.error("--inspect needs an Oracle --rom and runs separately from route scoring")
            room, x, y = args.inspect
            x, y = int(x), int(y)
            if not (0 <= x < 64 and 0 <= y < 64):
                parser.error("foot tile must be inside the 64 x 64 room")
            result = inspect_tile(args, normalize_hex(room), x, y)
            if args.format == "json":
                print(json.dumps(result, indent=2))
            else:
                print(f"{result['room_name']} at Tile8 ({x}, {y}) · ROM {result['rom_sha256']}")
                print(f"Approach: {args.approach or 'unrecorded'} · inventory: {args.inventory or 'unrecorded'}")
                for obj in result["object_bounds_at_tile"]:
                    print(f"Object {obj['id']} {obj['catalog_name']} · layer {obj['layer']} · anchor {obj['anchor']}")
                for door in result["doors_at_tile"]:
                    print(f"Door {door['direction']} {door['position']} · {door['type']} ({door['type_id']})")
                for chest in result["room_chests"]:
                    print(f"Room chest {chest['item_id']} · {chest['item_name']} ({chest['item_name_source']})")
                print(result["collision_model"], result["collision"], result["load_state"])
                print(f"Tile types: {result['tile_type_source']} · replayed: {result['tile_types_replayed']}")
                for handler in result["oracle_source_handlers"]:
                    print(handler)
                print(result["limit"])
            return 0
        if args.project_context or args.approach or args.inventory:
            parser.error("--project-context, --approach and --inventory require --inspect")
        if args.diff:
            old_rom, new_rom = Path(args.diff[0]), Path(args.diff[1])
            diff_rooms = rooms_list
            if diff_rooms is None and args.route:
                spec = load_route_spec(resolve_route_path(args.route))
                diff_rooms = [normalize_hex(r) for r in spec.get("rooms", [])]
            result = run_diff(
                old_rom,
                new_rom,
                z3ed_bin=args.z3ed,
                rooms=diff_rooms,
                maps=_parse_hex_list(args.maps),
                skip_dungeon=args.skip_dungeon,
                skip_overworld=args.skip_overworld,
            )
            if args.format == "json":
                print(json.dumps(result, indent=2))
            else:
                print(_format_diff_text(result))
            return 0 if result["passed"] else 1

        if args.route and args.route.lower() == "all":
            if args.audit_json is None and args.rom is None:
                parser.error("--route all requires --rom <path> or --audit-json <path>")
            route_paths = sorted(DEFAULT_ROUTES_DIR.glob("*.json"))
            if not route_paths:
                raise ValueError(f"--route all found 0 route specs in {DEFAULT_ROUTES_DIR}")
            results = [
                _run_route(args, path, load_route_spec(path), rooms_list, rooms_filter)
                for path in route_paths
            ]
            if args.format == "json":
                print(json.dumps({"mode": "route_all", "routes": results,
                                  "passed": all(r["passed"] for r in results)}, indent=2))
            else:
                print("\n".join(_format_route_text(r) for r in results))
            return 0 if all(r["passed"] for r in results) else 1

        if not args.route:
            if args.vanilla and args.dungeon:
                did = args.dungeon.upper()
                if did not in vanilla_profile.VANILLA_DUNGEON_BY_ID:
                    parser.error(f"Unknown vanilla dungeon {did!r}; choices: {sorted(vanilla_profile.VANILLA_DUNGEON_BY_ID)}")
                vd = vanilla_profile.VANILLA_DUNGEON_BY_ID[did]
                spec = {
                    "dungeon": vd.stop_id,
                    "name": vd.label,
                    "default_capabilities": ["foot"],
                    "rooms": [f"0x{r:02X}" for r in vd.rooms],
                    "legs": [],
                }
                args.strict_findings = True
                route_path = Path(f"<vanilla:{vd.stop_id}>")
            else:
                parser.error("Provide --route <spec>, --diff OLD NEW, or --vanilla --dungeon <ID>")
        else:
            route_path = resolve_route_path(args.route)
            spec = load_route_spec(route_path)

        if not args.audit_json and not args.rom:
            parser.error("Route mode requires either --rom <path> or --audit-json <path>")
        result = _run_route(args, route_path, spec, rooms_list, rooms_filter)
        if args.format == "json":
            print(json.dumps(result, indent=2))
        else:
            print(_format_route_text(result))
        return 0 if result["passed"] else 1
    except (OSError, RuntimeError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"prewalk: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
