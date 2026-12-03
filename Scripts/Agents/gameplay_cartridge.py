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


def check_gameplay_sha(actual: str) -> Path:
    """On a configured Oracle host, aliases and in-memory copies must match the selection."""
    path = selection_path()
    selected, expected = selected_cartridge(actual)
    if actual != expected:
        raise ValueError(f"STALE or unverified gameplay cartridge {actual}. "
                         f"Selected {selected} ({expected}). See {path}.")
    return selected
