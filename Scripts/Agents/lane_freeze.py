#!/usr/bin/env python3
"""Write FREEZE.md and sync CONTROLLER_*/PRIVATE_LANE.md SHA lines for a lane."""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

FREEZE_SHA_RE = re.compile(
    r"(?P<prefix>\*\*Freeze SHA-256:\*\*|Freeze SHA-256:)\s*`?(?P<sha>[0-9a-fA-F]{64})`?"
)
LANE_EXPORT_RE = re.compile(
    r"(export\s+OOS_GAMEPLAY_LANE=)([A-Za-z0-9_.-]+)"
)


def write_freeze_md(
    handoff_dir: Path,
    *,
    lane: str,
    playable_sha: str,
    editable_sha: str,
    based_on: str,
    playable_path: str,
    editable_path: str,
    proof_sha: str | None = None,
    merged_sha: str | None = None,
    live_baseline_sha: str | None = None,
    registered_at: str | None = None,
) -> Path:
    handoff_dir = handoff_dir.expanduser()
    handoff_dir.mkdir(parents=True, exist_ok=True)
    ts = registered_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = (
        f"# FREEZE — `{lane}`\n\n"
        f"- registered_at: `{ts}`\n"
        f"- lane: `{lane}`\n"
        f"- playable_sha: `{playable_sha}`\n"
        f"- editable_sha: `{editable_sha}`\n"
        f"- based_on (live baseline): `{based_on}`\n"
        f"- proof_sha (boot target): `{proof_sha or playable_sha}`\n"
        f"- merged_sha (rebuild input): `{merged_sha or editable_sha}`\n"
        f"- live_baseline_sha: `{live_baseline_sha or based_on}`\n"
        f"- playable path: `{playable_path}`\n"
        f"- editable / work.sfc path: `{editable_path}`\n\n"
        "Any byte change at the playable/editable paths invalidates this lane until "
        "`oos_coord.py register-lane --refresh`.\n"
    )
    path = handoff_dir / "FREEZE.md"
    path.write_text(body, encoding="utf-8")
    return path


def patch_sha_docs(handoff_dir: Path, *, lane: str, playable_sha: str) -> list[str]:
    """Patch Freeze SHA-256 and OOS_GAMEPLAY_LANE lines in CONTROLLER_*/PRIVATE_LANE.md."""
    handoff_dir = handoff_dir.expanduser()
    touched: list[str] = []
    if not handoff_dir.is_dir():
        return touched
    patterns = ("CONTROLLER_*.md", "PRIVATE_LANE.md", "CONTROLLER.md")
    files: list[Path] = []
    for pat in patterns:
        files.extend(sorted(handoff_dir.glob(pat)))
    # de-dupe
    seen: set[Path] = set()
    unique = []
    for f in files:
        if f not in seen and f.is_file():
            seen.add(f)
            unique.append(f)
    for path in unique:
        text = path.read_text(encoding="utf-8")
        new = text
        if FREEZE_SHA_RE.search(new):
            new = FREEZE_SHA_RE.sub(
                lambda m: f"{m.group('prefix')} `{playable_sha}`",
                new,
                count=1,
            )
        elif "Freeze SHA" not in new and path.name.startswith("CONTROLLER"):
            new = new.rstrip() + f"\n\n**Freeze SHA-256:** `{playable_sha}`\n"
        if LANE_EXPORT_RE.search(new):
            new = LANE_EXPORT_RE.sub(rf"\g<1>{lane}", new, count=1)
        elif path.name == "PRIVATE_LANE.md" and "OOS_GAMEPLAY_LANE" not in new:
            new = f"`export OOS_GAMEPLAY_LANE={lane}`\n\n" + new
        if new != text:
            path.write_text(new, encoding="utf-8")
            touched.append(str(path))
    return touched


def sync_lane_docs(handoff_dir: Path, lane_entry: dict[str, Any], *, lane: str) -> dict[str, Any]:
    freeze = write_freeze_md(
        handoff_dir,
        lane=lane,
        playable_sha=str(lane_entry["playable_sha256"]),
        editable_sha=str(lane_entry["editable_sha256"]),
        based_on=str(lane_entry["based_on"]),
        playable_path=str(lane_entry["playable"]),
        editable_path=str(lane_entry["editable"]),
        proof_sha=lane_entry.get("proof_sha"),
        merged_sha=lane_entry.get("merged_sha"),
        live_baseline_sha=lane_entry.get("live_baseline_sha"),
        registered_at=lane_entry.get("registered_at"),
    )
    patched = patch_sha_docs(
        handoff_dir, lane=lane, playable_sha=str(lane_entry["playable_sha256"])
    )
    return {"freeze_md": str(freeze), "patched": patched}
