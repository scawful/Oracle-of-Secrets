#!/usr/bin/env python3
"""Shared portable donor-path formatting and resolution helpers.

Used by both graphics provenance validation (`check_gfx_provenance.py`) and
MCGFX object catalog writer/readers (`mcgfx_object_catalog.py`,
`build_wave1_dungeon_kits.py`, etc.) so all catalog/provenance paths expand
through one canonical resolver.
"""
from __future__ import annotations

import os
from pathlib import Path
import warnings

PORTABLE_VAR_NAMES: tuple[str, ...] = (
    "OOS_REFERENCE_LIBRARY",
    "ORACLES_DISASM",
    "OOS_ORACLES_DISASM",
    "OOS_THIRD_PARTY",
    "OOS_AFS_PROJECT",
)


class LegacyAbsolutePathWarning(UserWarning):
    """Emitted when a legacy machine-specific absolute path is resolved."""


def _effective_home(home: Path | None = None) -> Path:
    return (home if home is not None else Path.home()).expanduser()


def default_reflib(home: Path | None = None) -> Path:
    env_val = os.environ.get("OOS_REFERENCE_LIBRARY")
    if env_val:
        return Path(env_val).expanduser()
    return _effective_home(home) / "Zelda/ReferenceLibrary"


def default_third_party(home: Path | None = None) -> Path:
    env_val = os.environ.get("OOS_THIRD_PARTY")
    if env_val:
        return Path(env_val).expanduser()
    return _effective_home(home) / "src/third_party"


def default_oracles_disasm(
    third_party: Path | None = None,
    *,
    home: Path | None = None,
) -> Path:
    if third_party is not None:
        return third_party / "oracles-disasm"
    env_val = os.environ.get("ORACLES_DISASM") or os.environ.get("OOS_ORACLES_DISASM")
    if env_val:
        return Path(env_val).expanduser()
    return default_third_party(home=home) / "oracles-disasm"


def default_afs_project(home: Path | None = None) -> Path:
    env_val = os.environ.get("OOS_AFS_PROJECT")
    if env_val:
        return Path(env_val).expanduser()
    return _effective_home(home) / ".context/projects/oracle-of-secrets"


def is_portable_var_path(raw: str) -> bool:
    """Return True if raw starts with a supported portable $VAR/ or ${VAR}/ prefix."""
    for var_name in PORTABLE_VAR_NAMES:
        if (
            raw == f"${var_name}"
            or raw == f"${{{var_name}}}"
            or raw.startswith(f"${var_name}/")
            or raw.startswith(f"${{{var_name}}}/")
        ):
            return True
    return False


def is_portable_path(raw: str) -> bool:
    """Return True if raw is already in portable ($VAR/, ${VAR}/, ~/, or relative) form."""
    if not raw:
        return True
    if is_portable_var_path(raw) or raw == "~" or raw.startswith("~/"):
        return True
    return not Path(raw).is_absolute()


def resolve_donor_path(
    raw: str,
    repo_root: Path,
    reflib: Path | None = None,
    *,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
    warn_legacy_absolute: bool = True,
) -> Path:
    """Resolve portable ($VAR/, ${VAR}/, ~/, repo-relative) or legacy absolute paths.

    Legacy absolute paths are still accepted for backward compatibility, emitting
    a `LegacyAbsolutePathWarning` when `warn_legacy_absolute` is True.
    """
    ref = reflib if reflib is not None else default_reflib(home=home)
    tp = third_party if third_party is not None else default_third_party(home=home)
    disasm = (
        oracles_disasm
        if oracles_disasm is not None
        else default_oracles_disasm(third_party=third_party, home=home)
    )
    afs = afs_project if afs_project is not None else default_afs_project(home=home)
    for var_name, base_path in (
        ("OOS_REFERENCE_LIBRARY", ref),
        ("ORACLES_DISASM", disasm),
        ("OOS_ORACLES_DISASM", disasm),
        ("OOS_THIRD_PARTY", tp),
        ("OOS_AFS_PROJECT", afs),
    ):
        if raw == f"${var_name}" or raw == f"${{{var_name}}}":
            return base_path
        for prefix in (f"${var_name}/", f"${{{var_name}}}/"):
            if raw.startswith(prefix):
                return base_path / raw[len(prefix) :]
    if raw == "~" or raw.startswith("~/"):
        base_home = _effective_home(home)
        return base_home if raw == "~" else base_home / raw[2:]
    p = Path(raw)
    if p.is_absolute():
        if warn_legacy_absolute:
            warnings.warn(
                f"Legacy absolute donor path {raw!r}; rewrite to portable "
                "$ORACLES_DISASM/$OOS_REFERENCE_LIBRARY/~/repo-relative form",
                LegacyAbsolutePathWarning,
                stacklevel=2,
            )
        return p
    return repo_root / p


def portable_donor_path(
    path: Path | str,
    repo_root: Path,
    reflib: Path | None = None,
    *,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> str:
    """Format donor path portably (repo-relative, $VAR/..., or ~/... when possible).

    Already-portable `$VAR/...`, `${VAR}/...`, and `~/...` strings are preserved as-is.
    Unmatched absolute paths outside every portable root (e.g. `/tmp/...` or
    macOS `/var/folders/...`) are returned as `str(path)` without symlink churn.
    """
    if isinstance(path, str):
        if is_portable_var_path(path) or path == "~" or path.startswith("~/"):
            return path
        raw_path = Path(path)
    else:
        raw_path = path

    repo_res = repo_root.expanduser().resolve()
    if raw_path.is_absolute() or str(raw_path).startswith("~"):
        resolved = raw_path.expanduser().resolve()
    else:
        resolved = (repo_res / raw_path).resolve()

    try:
        rel = resolved.relative_to(repo_res)
        if rel.parts:
            return rel.as_posix()
    except ValueError:
        pass

    ref = (reflib if reflib is not None else default_reflib(home=home)).expanduser().resolve()
    disasm = (
        oracles_disasm
        if oracles_disasm is not None
        else default_oracles_disasm(third_party=third_party, home=home)
    ).expanduser().resolve()
    tp = (third_party if third_party is not None else default_third_party(home=home)).expanduser().resolve()
    afs = (afs_project if afs_project is not None else default_afs_project(home=home)).expanduser().resolve()
    home_res = _effective_home(home).resolve()
    for prefix, base in (
        ("$OOS_REFERENCE_LIBRARY/", ref),
        ("$ORACLES_DISASM/", disasm),
        ("$OOS_THIRD_PARTY/", tp),
        ("$OOS_AFS_PROJECT/", afs),
        ("~/", home_res),
    ):
        try:
            rel = resolved.relative_to(base)
            if rel.parts:
                return prefix + rel.as_posix()
        except ValueError:
            continue
    return str(raw_path)
