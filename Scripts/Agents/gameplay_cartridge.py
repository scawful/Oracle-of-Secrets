"""Resolve the project owner's verified gameplay selection before loading a cartridge."""
from __future__ import annotations

import configparser
import hashlib
from functools import lru_cache
import json
import os
from pathlib import Path


def selection_path() -> Path:
    return Path(os.environ.get("OOS_GAMEPLAY_SELECTION") or
                Path.home() / ".context/projects/oracle-of-secrets/scratchpad/operations/gameplay_cartridge.json")


def sha256_file(path: Path) -> str:
    stat = path.stat()
    return _file_digest(path, (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))


@lru_cache(maxsize=16)
def _file_digest(path: Path, identity: tuple[int, ...]) -> str:
    # A forked controller search reuses the same immutable input many times.
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_selection(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        if data["version"] != 1:
            raise ValueError("unsupported selection version")
        return data
    except (ValueError, OSError, KeyError, TypeError) as error:
        raise ValueError(f"Cannot verify gameplay selection {path}: {error}") from error


def selected_cartridge(actual: str | None = None) -> tuple[Path, str]:
    """Recheck both saved input and published output against the same owner record."""
    selection = read_selection(selection_path())
    shared = selection["current"]
    descriptor = Path(shared["project"]).expanduser()
    config = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        config.read_string(descriptor.read_text())
    except configparser.Error as error:
        raise ValueError(f"Unreadable saved project {descriptor}: {error}") from error
    for role, configured in (("editable", config["files"]["rom_filename"]),
                             ("playable", config["build"]["build_target"])):
        if (descriptor.parent / configured).resolve() != Path(shared[role]).expanduser().resolve():
            raise ValueError(f"The saved project now points its {role} to {configured}. Refresh {selection_path()}")
    lane = os.environ.get("OOS_GAMEPLAY_LANE", "current")
    if actual and "OOS_GAMEPLAY_LANE" not in os.environ and actual != shared["playable_sha256"]:
        # Explicitly supplied bytes may belong to a verified private route.
        for name, entry in selection.get("lanes", {}).items():
            if entry.get("playable_sha256") == actual and entry.get("based_on") == shared["playable_sha256"]:
                lane = name
                break
    if lane == "current":
        chosen = shared
    else:
        chosen = selection.get("lanes", {}).get(lane)
        if not chosen or chosen.get("based_on") != shared["playable_sha256"]:
            raise ValueError(f"No current verified cartridge for gameplay lane {lane!r}")
    entries = (shared,) if lane == "current" else (shared, chosen)
    for entry in entries:
        for role in ("editable", "playable"):
            path = Path(entry[role]).expanduser()
            observed = sha256_file(path)
            if observed != entry[role + "_sha256"]:
                raise ValueError(f"{role} changed at {path}: {observed}. Reconcile the saved project, "
                                 f"build receipt and player camera in {selection_path()}")
    return Path(chosen["playable"]).expanduser(), chosen["playable_sha256"]


PINNED_PLAYABLE_ENV = "OOS_PINNED_PLAYABLE_SHA256"
HISTORY_LIMIT = 16


def _normalize_sha256(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip().lower()
    if len(text) != 64 or any(ch not in "0123456789abcdef" for ch in text):
        raise ValueError(f"Invalid SHA-256 digest {value!r}; expected 64 hex characters")
    return text


def check_pinned_playable_sha(actual: str, pinned_sha: str, path: Path | None = None) -> Path:
    """Verify a read-only pinned snapshot against current, lanes, or recorded promotion history.

    Prevents an unrelated mid-flight live-ROM promotion from breaking a read-only
    review or proof job that explicitly pinned a previously verified playable SHA-256,
    while still refusing any unrecorded/unverified ROM bytes.
    """
    expected = _normalize_sha256(pinned_sha)
    actual_norm = _normalize_sha256(actual)
    if actual_norm != expected:
        raise ValueError(
            f"Pinned playable SHA mismatch: ROM is {actual_norm}, expected pinned {expected}."
        )
    sel_path = path or selection_path()
    selection = read_selection(sel_path)
    candidates: list[dict] = []
    current = selection.get("current")
    if isinstance(current, dict):
        candidates.append(current)
    for entry in (selection.get("lanes") or {}).values():
        if isinstance(entry, dict):
            candidates.append(entry)
    for entry in (selection.get("history") or []):
        if isinstance(entry, dict):
            candidates.append(entry)
    for entry in candidates:
        if str(entry.get("playable_sha256", "")).lower() == expected:
            playable = entry.get("playable")
            return Path(playable).expanduser() if playable else sel_path
    raise ValueError(
        f"Pinned SHA {expected} is not a recorded verified playable cartridge in {sel_path}."
    )


def check_gameplay_sha(actual: str, pinned_sha: str | None = None) -> Path:
    """On a configured Oracle host, aliases and in-memory copies must match the selection."""
    if pinned_sha is None:
        pinned_sha = os.environ.get(PINNED_PLAYABLE_ENV) or None
    if pinned_sha:
        return check_pinned_playable_sha(actual, pinned_sha)
    path = selection_path()
    selected, expected = selected_cartridge(actual)
    if actual != expected:
        raise ValueError(f"STALE or unverified gameplay cartridge {actual}. "
                         f"Selected {selected} ({expected}). See {path}.")
    return selected


def record_promotion(
    *,
    project: Path,
    editable: Path,
    editable_sha256: str,
    playable: Path,
    playable_sha256: str,
    source: str,
    rollback: Path | str | None = None,
    evidence: Path | str | None = None,
    promoted_by: str | None = None,
    promoted_at: str | None = None,
    git_commit: str | None = None,
    path: Path | None = None,
) -> dict:
    """Atomically update gameplay_cartridge.json, moving prior `current` into `history`."""
    sel_path = path or selection_path()
    if sel_path.is_file():
        selection = read_selection(sel_path)
    else:
        selection = {"version": 1, "current": {}, "lanes": {}}
    prev = selection.get("current")
    history = list(selection.get("history") or [])
    if isinstance(prev, dict) and prev.get("playable_sha256"):
        if prev.get("playable_sha256") != playable_sha256 or prev.get("editable_sha256") != editable_sha256:
            archived = dict(prev)
            if promoted_at:
                archived.setdefault("superseded_at", promoted_at)
            history = [h for h in history if h.get("playable_sha256") != archived.get("playable_sha256")]
            history.append(archived)
            if len(history) > HISTORY_LIMIT:
                history = history[-HISTORY_LIMIT:]
    new_current = dict(prev) if isinstance(prev, dict) else {}
    new_current.update({
        "project": str(project.expanduser().resolve()),
        "editable": str(editable.expanduser().resolve()),
        "editable_sha256": _normalize_sha256(editable_sha256),
        "playable": str(playable.expanduser().resolve()),
        "playable_sha256": _normalize_sha256(playable_sha256),
        "source": source,
    })
    if rollback is not None:
        new_current["rollback"] = str(rollback)
    if evidence is not None:
        new_current["evidence"] = str(evidence)
    if promoted_by:
        new_current["promoted_by"] = promoted_by
    if promoted_at:
        new_current["promoted_at"] = promoted_at
    if git_commit:
        new_current["git_commit"] = git_commit
    selection["version"] = 1
    selection["current"] = new_current
    if history:
        selection["history"] = history
    selection.setdefault("lanes", {})
    sel_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = sel_path.with_name(f".{sel_path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, sel_path)
    return selection


def record_lane(
    *,
    name: str,
    project: Path,
    editable: Path,
    playable: Path,
    based_on: str | None = None,
    evidence: Path | str | None = None,
    registered_by: str | None = None,
    registered_at: str | None = None,
    note: str | None = None,
    merged_sha: str | None = None,
    proof_sha: str | None = None,
    supersedes: str | None = None,
    path: Path | None = None,
    refresh: bool = False,
) -> dict:
    """Atomically upsert a private gameplay lane pinned to shared current.playable_sha256.

    Hashes editable/playable on disk. Requires based_on == current.playable_sha256
    (or based_on omitted, in which case current is used). Any later byte change at
    those paths invalidates the lane via selected_cartridge().
    """
    if not name or not str(name).strip() or str(name).strip() == "current":
        raise ValueError("lane name must be a nonempty id other than 'current'")
    lane_name = str(name).strip()
    sel_path = path or selection_path()
    selection = read_selection(sel_path) if sel_path.is_file() else {
        "version": 1, "current": {}, "lanes": {},
    }
    current = selection.get("current")
    if not isinstance(current, dict) or not current.get("playable_sha256"):
        raise ValueError(f"No shared current playable cartridge in {sel_path}")
    live_baseline = _normalize_sha256(str(current["playable_sha256"]))
    expected_based_on = _normalize_sha256(based_on) if based_on else live_baseline
    if expected_based_on != live_baseline:
        raise ValueError(
            f"lane based_on {expected_based_on} != current.playable_sha256 {live_baseline}"
        )
    editable_path = editable.expanduser().resolve()
    playable_path = playable.expanduser().resolve()
    if not editable_path.is_file():
        raise ValueError(f"editable ROM missing: {editable_path}")
    if not playable_path.is_file():
        raise ValueError(f"playable ROM missing: {playable_path}")
    editable_sha = sha256_file(editable_path)
    playable_sha = sha256_file(playable_path)
    lanes = dict(selection.get("lanes") or {})
    prev = lanes.get(lane_name) if isinstance(lanes.get(lane_name), dict) else {}
    if prev and not refresh and prev.get("playable_sha256") == playable_sha and prev.get(
        "editable_sha256"
    ) == editable_sha:
        # Idempotent re-register of identical bytes.
        return selection
    entry = {
        "project": str(project.expanduser().resolve()),
        "editable": str(editable_path),
        "editable_sha256": editable_sha,
        "playable": str(playable_path),
        "playable_sha256": playable_sha,
        "based_on": live_baseline,
        "live_baseline_sha": live_baseline,
        "merged_sha": _normalize_sha256(merged_sha) if merged_sha else editable_sha,
        "proof_sha": _normalize_sha256(proof_sha) if proof_sha else playable_sha,
    }
    if evidence is not None:
        entry["evidence"] = str(evidence)
    if registered_by:
        entry["registered_by"] = registered_by
    if registered_at:
        entry["registered_at"] = registered_at
    if note:
        entry["note"] = note
    if supersedes:
        entry["supersedes"] = _normalize_sha256(supersedes)
    elif prev.get("playable_sha256") and prev.get("playable_sha256") != playable_sha:
        entry["supersedes"] = prev["playable_sha256"]
    lanes[lane_name] = entry
    selection["version"] = 1
    selection["lanes"] = lanes
    selection.setdefault("current", current)
    selection.setdefault("history", selection.get("history") or [])
    sel_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = sel_path.with_name(f".{sel_path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, sel_path)
    return selection


def lane_status(name: str, path: Path | None = None) -> dict:
    """Return VALID / INVALIDATED / MISSING for a named private lane."""
    sel_path = path or selection_path()
    selection = read_selection(sel_path)
    lanes = selection.get("lanes") or {}
    entry = lanes.get(name)
    if not isinstance(entry, dict):
        return {"lane": name, "status": "MISSING", "selection": str(sel_path)}
    problems: list[str] = []
    current = selection.get("current") or {}
    live = str(current.get("playable_sha256", "")).lower()
    if entry.get("based_on") != live:
        problems.append(
            f"based_on {entry.get('based_on')} != current.playable_sha256 {live}"
        )
    for role in ("editable", "playable"):
        rom_path = Path(str(entry.get(role, ""))).expanduser()
        expected = str(entry.get(f"{role}_sha256", "")).lower()
        if not rom_path.is_file():
            problems.append(f"{role} missing: {rom_path}")
            continue
        observed = sha256_file(rom_path)
        if observed != expected:
            problems.append(f"{role} changed: disk={observed} freeze={expected}")
    status = "VALID" if not problems else "INVALIDATED"
    return {
        "lane": name,
        "status": status,
        "problems": problems,
        "playable_sha256": entry.get("playable_sha256"),
        "editable_sha256": entry.get("editable_sha256"),
        "based_on": entry.get("based_on"),
        "proof_sha": entry.get("proof_sha"),
        "merged_sha": entry.get("merged_sha"),
        "live_baseline_sha": entry.get("live_baseline_sha") or live,
        "selection": str(sel_path),
    }
