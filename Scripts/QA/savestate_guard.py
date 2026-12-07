#!/usr/bin/env python3
"""Fail-closed savestate provenance guard (scawful 2026-12-07).

Refuses loading any emulator savestate (.mss/.state/.lssf) unless its recorded
ROM identity (SHA-256 or SHA-1) matches the ROM being executed. Prevents stale
or cross-build savestates from injecting old VRAM/CGRAM/WRAM into visual or
gameplay proofs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

COLD_BOOT_ALTERNATIVE = (
    "Cold-boot from a .srm battery save (or fresh overworld/dungeon entrance) "
    "or capture a fresh savestate stamped on this exact ROM build."
)

_LIVE_SNAPSHOT_LIMIT = 4096
_LIVE_SNAPSHOTS: dict[str, set[str]] = {}


class SavestateMismatchError(ValueError):
    """Raised when a savestate is missing provenance or comes from another ROM."""


def _file_hashes(path: Path) -> tuple[str, str]:
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), hashlib.sha1(data).hexdigest()


def _normalize_hash(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    norm = value.strip().lower()
    if not norm or set(norm) == {"0"}:
        return None
    return norm


def sidecar_candidates(state_path: Path) -> tuple[Path, ...]:
    return (
        Path(f"{state_path}.sha256.json"),
        Path(f"{state_path}.meta.json"),
        Path(f"{state_path}.json"),
        state_path.with_suffix(".json"),
    )


def register_live_snapshot(state_blob: bytes, *, rom_sha256: str) -> str:
    """Record an in-process savestate blob captured from `rom_sha256`."""
    norm_rom = _normalize_hash(rom_sha256)
    if not norm_rom:
        raise ValueError("register_live_snapshot requires a non-empty rom_sha256")
    state_sha256 = hashlib.sha256(state_blob).hexdigest()
    if state_sha256 not in _LIVE_SNAPSHOTS and len(_LIVE_SNAPSHOTS) >= _LIVE_SNAPSHOT_LIMIT:
        oldest = next(iter(_LIVE_SNAPSHOTS))
        del _LIVE_SNAPSHOTS[oldest]
    _LIVE_SNAPSHOTS.setdefault(state_sha256, set()).add(norm_rom)
    return state_sha256


def stamp_savestate_sidecar(
    state_path: Path | str,
    *,
    rom_path: Path | str | None = None,
    rom_sha256: str | None = None,
    rom_sha1: str | None = None,
    extra: dict[str, Any] | None = None,
) -> Path:
    """Write a provenance sidecar next to a freshly captured savestate."""
    sp = Path(state_path)
    if not sp.is_file():
        raise FileNotFoundError(f"Savestate not found: {sp}")
    if rom_path is not None:
        rp = Path(rom_path)
        sha256, sha1 = _file_hashes(rp)
        rom_sha256 = rom_sha256 or sha256
        rom_sha1 = rom_sha1 or sha1
    norm_256 = _normalize_hash(rom_sha256)
    norm_1 = _normalize_hash(rom_sha1)
    if not norm_256 and not norm_1:
        raise ValueError("stamp_savestate_sidecar requires rom_path, rom_sha256, or rom_sha1")

    state_sha256 = hashlib.sha256(sp.read_bytes()).hexdigest()
    payload: dict[str, Any] = {
        "schema_version": 1,
        "state_file": sp.name,
        "state_sha256": state_sha256,
        "rom_sha256": norm_256,
        "rom_sha1": norm_1,
        "stamped_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if extra:
        payload.update(extra)
    out_path = Path(f"{sp}.sha256.json")
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out_path


def _extract_hashes(meta: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    rom_obj = meta.get("rom") if isinstance(meta.get("rom"), dict) else {}
    state_obj = meta.get("state") if isinstance(meta.get("state"), dict) else {}
    rom_sha256 = (
        meta.get("rom_sha256")
        or meta.get("playable_sha256")
        or rom_obj.get("sha256")
    )
    rom_sha1 = (
        meta.get("rom_sha1")
        or meta.get("playable_sha1")
        or rom_obj.get("sha1")
    )
    state_sha256 = meta.get("state_sha256") or state_obj.get("sha256")
    return (
        _normalize_hash(str(rom_sha256)) if rom_sha256 else None,
        _normalize_hash(str(rom_sha1)) if rom_sha1 else None,
        _normalize_hash(str(state_sha256)) if state_sha256 else None,
    )


def _resolve_target_hashes(
    *,
    rom_path: Path | str | None = None,
    rom_sha256: str | None = None,
    rom_sha1: str | None = None,
) -> tuple[str | None, str | None]:
    if rom_path is not None:
        rp = Path(rom_path)
        if not rp.is_file():
            raise SavestateMismatchError(
                f"Refusing savestate load: target ROM not found at {rp}. {COLD_BOOT_ALTERNATIVE}"
            )
        calc256, calc1 = _file_hashes(rp)
        rom_sha256 = rom_sha256 or calc256
        rom_sha1 = rom_sha1 or calc1
    return _normalize_hash(rom_sha256), _normalize_hash(rom_sha1)


def require_matching_savestate(
    state_path: Path | str,
    *,
    rom_path: Path | str | None = None,
    rom_sha256: str | None = None,
    rom_sha1: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fail closed unless `state_path` has provenance metadata matching the target ROM."""
    sp = Path(state_path)
    if not sp.is_file():
        raise FileNotFoundError(f"Savestate not found: {sp}")

    target_256, target_1 = _resolve_target_hashes(
        rom_path=rom_path,
        rom_sha256=rom_sha256,
        rom_sha1=rom_sha1,
    )
    if not target_256 and not target_1:
        raise SavestateMismatchError(
            f"Refusing savestate {sp}: target ROM identity (rom_path/rom_sha256/rom_sha1) is required. "
            f"{COLD_BOOT_ALTERNATIVE}"
        )

    meta_source: str | None = None
    meta: dict[str, Any] | None = None
    used_inline_metadata = False
    for cand in sidecar_candidates(sp):
        if cand.is_file():
            try:
                loaded = json.loads(cand.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise SavestateMismatchError(
                    f"Unreadable savestate metadata {cand}: {exc}. {COLD_BOOT_ALTERNATIVE}"
                ) from exc
            if isinstance(loaded, dict):
                meta_source = str(cand)
                meta = loaded
                break

    if meta is None and isinstance(metadata, dict):
        meta_source = "inline metadata"
        meta = metadata
        used_inline_metadata = True

    if meta is None or meta_source is None:
        raise SavestateMismatchError(
            f"Refusing unprovenanced savestate {sp}: no sidecar ROM hash found. "
            f"{COLD_BOOT_ALTERNATIVE}"
        )

    rec_256, rec_1, rec_state_256 = _extract_hashes(meta)
    if not rec_256 and not rec_1:
        raise SavestateMismatchError(
            f"Refusing savestate {sp}: {meta_source} lacks rom_sha256/rom_sha1. "
            f"{COLD_BOOT_ALTERNATIVE}"
        )

    if used_inline_metadata and not rec_state_256:
        raise SavestateMismatchError(
            f"Refusing savestate {sp}: inline metadata lacks state_sha256 to bind file bytes. "
            f"{COLD_BOOT_ALTERNATIVE}"
        )

    matched = False
    if target_256 and rec_256:
        if rec_256 != target_256:
            raise SavestateMismatchError(
                f"Refusing cross-build savestate {sp}: recorded rom_sha256={rec_256[:16]} "
                f"!= target rom_sha256={target_256[:16]} (stale savestates bake old VRAM/WRAM). "
                f"{COLD_BOOT_ALTERNATIVE}"
            )
        matched = True
    if target_1 and rec_1:
        if rec_1 != target_1:
            raise SavestateMismatchError(
                f"Refusing cross-build savestate {sp}: recorded rom_sha1={rec_1[:16]} "
                f"!= target rom_sha1={target_1[:16]} (stale savestates bake old VRAM/WRAM). "
                f"{COLD_BOOT_ALTERNATIVE}"
            )
        matched = True
    if not matched:
        raise SavestateMismatchError(
            f"Refusing savestate {sp}: cannot compare recorded hashes ({rec_256}/{rec_1}) "
            f"against target ({target_256}/{target_1}). {COLD_BOOT_ALTERNATIVE}"
        )

    if rec_state_256:
        actual_state_256 = hashlib.sha256(sp.read_bytes()).hexdigest()
        if actual_state_256 != rec_state_256:
            raise SavestateMismatchError(
                f"Refusing tampered/corrupted savestate {sp}: state_sha256 mismatch. "
                f"{COLD_BOOT_ALTERNATIVE}"
            )

    return meta


def require_matching_savestate_bytes(
    state_blob: bytes,
    *,
    rom_path: Path | str | None = None,
    rom_sha256: str | None = None,
    rom_sha1: str | None = None,
    state_path: Path | str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fail closed for raw savestate bytes (e.g. LakeSNES in-memory blobs).

    Bytes are accepted only when:
    - `state_path` is provided, passes `require_matching_savestate(...)`, and its
      on-disk bytes match `state_blob`, OR
    - `state_blob` was registered in-process via `register_live_snapshot` on the
      exact same `rom_sha256`.
    """
    target_256, target_1 = _resolve_target_hashes(
        rom_path=rom_path,
        rom_sha256=rom_sha256,
        rom_sha1=rom_sha1,
    )
    if not target_256 and not target_1:
        raise SavestateMismatchError(
            f"Refusing in-memory savestate blob: target ROM identity (rom_path/rom_sha256/rom_sha1) is required. "
            f"{COLD_BOOT_ALTERNATIVE}"
        )

    blob_sha256 = hashlib.sha256(state_blob).hexdigest()
    if state_path is not None:
        meta = require_matching_savestate(
            state_path,
            rom_path=rom_path,
            rom_sha256=target_256,
            rom_sha1=target_1,
            metadata=metadata,
        )
        disk_sha256 = hashlib.sha256(Path(state_path).read_bytes()).hexdigest()
        if disk_sha256 != blob_sha256:
            raise SavestateMismatchError(
                f"Refusing mismatched savestate bytes for {state_path}: in-memory blob does not match file bytes. "
                f"{COLD_BOOT_ALTERNATIVE}"
            )
        return meta

    if not target_256:
        raise SavestateMismatchError(
            f"Refusing unprovenanced in-memory savestate blob (state_sha256={blob_sha256[:16]}): "
            f"rom_sha256 is required to verify live snapshots. {COLD_BOOT_ALTERNATIVE}"
        )

    recorded_roms = _LIVE_SNAPSHOTS.get(blob_sha256)
    if recorded_roms and target_256 in recorded_roms:
        return {
            "source": "live_snapshot",
            "rom_sha256": target_256,
            "state_sha256": blob_sha256,
        }
    if recorded_roms:
        other = sorted(recorded_roms)[0]
        raise SavestateMismatchError(
            f"Refusing cross-build in-memory savestate blob (state_sha256={blob_sha256[:16]}): "
            f"captured on rom_sha256={other[:16]} != target rom_sha256={target_256[:16]} "
            f"(stale savestates bake old VRAM/WRAM). {COLD_BOOT_ALTERNATIVE}"
        )
    raise SavestateMismatchError(
        f"Refusing unprovenanced in-memory savestate blob (state_sha256={blob_sha256[:16]}): "
        f"no stamped state_path or same-ROM live snapshot registration found. {COLD_BOOT_ALTERNATIVE}"
    )


def require_matching_savestate_for_bridge(
    state_path: Path | str,
    bridge: Any | None,
    *,
    rom_path: Path | str | None = None,
    rom_sha256: str | None = None,
    rom_sha1: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify `state_path` against explicit ROM identity or a Mesen bridge's active ROM."""
    eff_rom_path = rom_path
    eff_256 = _normalize_hash(rom_sha256)
    eff_1 = _normalize_hash(rom_sha1)

    if eff_rom_path is None and not eff_256 and not eff_1 and bridge is not None:
        info: dict[str, Any] | None = None
        for candidate in (bridge, getattr(bridge, "bridge", None)):
            if candidate is None or not hasattr(candidate, "get_rom_info"):
                continue
            try:
                raw = candidate.get_rom_info()
            except Exception:
                raw = None
            if isinstance(raw, dict):
                info = raw
                break
        if isinstance(info, dict):
            eff_256 = _normalize_hash(info.get("sha256") or info.get("rom_sha256"))
            eff_1 = _normalize_hash(info.get("sha1") or info.get("rom_sha1"))
            info_path = info.get("path") or info.get("romPath") or info.get("filename")
            if isinstance(info_path, str) and info_path.strip():
                candidate_path = Path(info_path)
                if candidate_path.is_file():
                    eff_rom_path = candidate_path

    if eff_rom_path is None and not eff_256 and not eff_1:
        raise SavestateMismatchError(
            f"Refusing savestate {state_path}: could not determine active ROM SHA-256/SHA-1 "
            f"from bridge or arguments. {COLD_BOOT_ALTERNATIVE}"
        )

    return require_matching_savestate(
        state_path,
        rom_path=eff_rom_path,
        rom_sha256=eff_256,
        rom_sha1=eff_1,
        metadata=metadata,
    )


def require_matching_slot_savestate(
    slot: int,
    *,
    rom_path: Path | str | None = None,
    rom_sha256: str | None = None,
    rom_sha1: str | None = None,
    save_states_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Fail closed on numeric slot loads unless a matching stamped `.mss` file is verified."""
    if save_states_dir is not None and rom_path is not None:
        rp = Path(rom_path)
        candidate = Path(save_states_dir) / f"{rp.stem}_{int(slot)}.mss"
        if candidate.is_file():
            return require_matching_savestate(
                candidate,
                rom_path=rp,
                rom_sha256=rom_sha256,
                rom_sha1=rom_sha1,
            )
    raise SavestateMismatchError(
        f"Refusing unprovenanced savestate slot {slot}: numeric slots cannot prove ROM build "
        f"SHA-256/SHA-1 provenance without a stamped sidecar. {COLD_BOOT_ALTERNATIVE}"
    )


def require_matching_library_savestate(
    state_id: str,
    *,
    rom_path: Path | str | None = None,
    rom_sha256: str | None = None,
    rom_sha1: str | None = None,
    manifest_path: Path | str | None = None,
    repo_root: Path | str | None = None,
) -> dict[str, Any]:
    """Resolve a `Data/debug/save_state_library.json` entry and verify its provenance."""
    root = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parents[2]
    mpath = Path(manifest_path) if manifest_path is not None else (root / "Data" / "debug" / "save_state_library.json")
    if not mpath.is_file():
        raise SavestateMismatchError(
            f"Refusing library savestate {state_id!r}: manifest not found at {mpath}. {COLD_BOOT_ALTERNATIVE}"
        )
    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SavestateMismatchError(
            f"Refusing library savestate {state_id!r}: unreadable manifest {mpath}: {exc}. {COLD_BOOT_ALTERNATIVE}"
        ) from exc

    lib_root = root / str(manifest.get("library_root", "Roms/SaveStates/library"))
    needle = str(state_id).strip()
    matched_entry: dict[str, Any] | None = None
    for entry in manifest.get("entries", []):
        if not isinstance(entry, dict):
            continue
        if needle in (
            str(entry.get("id", "")).strip(),
            str(entry.get("path", "")).strip(),
            str(entry.get("label", "")).strip(),
        ):
            matched_entry = entry
            break
    if matched_entry is None:
        raise SavestateMismatchError(
            f"Refusing library savestate {state_id!r}: entry not found in {mpath}. {COLD_BOOT_ALTERNATIVE}"
        )

    rel_path = str(matched_entry.get("path") or "").strip()
    if not rel_path:
        raise SavestateMismatchError(
            f"Refusing library savestate {state_id!r}: manifest entry lacks path. {COLD_BOOT_ALTERNATIVE}"
        )
    state_file = Path(rel_path)
    if not state_file.is_absolute():
        state_file = lib_root / state_file
    return require_matching_savestate(
        state_file,
        rom_path=rom_path,
        rom_sha256=rom_sha256,
        rom_sha1=rom_sha1,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Savestate ROM-SHA provenance guard")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_stamp = sub.add_parser("stamp", help="Write provenance sidecar for a savestate")
    p_stamp.add_argument("--state", required=True, type=Path)
    p_stamp.add_argument("--rom", required=True, type=Path)

    p_check = sub.add_parser("check", help="Verify savestate matches target ROM")
    p_check.add_argument("--state", required=True, type=Path)
    p_check.add_argument("--rom", required=True, type=Path)

    args = parser.parse_args(argv)
    if args.cmd == "stamp":
        out = stamp_savestate_sidecar(args.state, rom_path=args.rom)
        print(f"stamped: {out}")
        return 0
    if args.cmd == "check":
        try:
            meta = require_matching_savestate(args.state, rom_path=args.rom)
        except (SavestateMismatchError, FileNotFoundError, ValueError) as exc:
            print(f"REFUSED: {exc}", file=sys.stderr)
            return 2
        print(f"OK: {args.state} matches {args.rom} (rom_sha256={meta.get('rom_sha256')})")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
