"""The battery save that native tests boot from, and the loud failure when it is missing.

A save with a valid file 1 lets boot skip name entry. The old default
(oracle-of-secrets-scratch/claude-d8-boss-20261116/fixture.srm) was deleted and
runs silently stalled at name entry; now a missing seed fails before launch.
"""
from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SEED_REL = Path("Roms/SaveStates/oos168x/oos168x.srm")
COMMON_REPO = Path.home() / "src/hobby/oracle-of-secrets"


class MissingSeedError(RuntimeError):
    """No seed save: without one the boot stops at name entry."""


def resolve_default_seed(repo: Path = REPO, common_repo: Path = COMMON_REPO) -> Path:
    """This checkout's seed save, else the common checkout's (worktrees have no Roms/)."""
    local = repo / SEED_REL
    return local if local.is_file() else common_repo / SEED_REL


def require_seed(seed: Path | None, *, what: str = "the run") -> Path:
    """Return `seed` if it is a file; otherwise raise MissingSeedError before any launch."""
    if seed is None or not Path(seed).is_file():
        raise MissingSeedError(
            f"seed save not found: {seed}. Without a save {what} stalls at name entry; "
            f"pass --seed PATH (default {REPO / SEED_REL}, else {COMMON_REPO / SEED_REL})")
    return Path(seed)


DEFAULT_SEED = resolve_default_seed()
