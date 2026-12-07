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


class SavestateMismatchError(ValueError):
    """Raised when a savestate is missing provenance or comes from another ROM."""


def _file_hashes(path: Path) -> tuple[str, str]:
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), hashlib.sha1(data).hexdigest()


def sidecar_candidates(state_path: Path) -> tuple[Path, ...]:
    return (
        Path(f"{state_path}.sha256.json"),
        Path(f"{state_path}.meta.json"),
        Path(f"{state_path}.json"),
        state_path.with_suffix(".json"),
    )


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
    if not rom_sha256 and not rom_sha1:
        raise ValueError("stamp_savestate_sidecar requires rom_path, rom_sha256, or rom_sha1")

    state_sha256 = hashlib.sha256(sp.read_bytes()).hexdigest()
    payload: dict[str, Any] = {
        "schema_version": 1,
        "state_file": sp.name,
        "state_sha256": state_sha256,
        "rom_sha256": (rom_sha256 or "").lower() or None,
        "rom_sha1": (rom_sha1 or "").lower() or None,
        "stamped_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if extra:
        payload.update(extra)
    out_path = Path(f"{sp}.sha256.json")
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out_path


def _extract_hashes(meta: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    rom_sha256 = (
        meta.get("rom_sha256")
        or meta.get("playable_sha256")
        or (meta.get("rom") or {}).get("sha256") if isinstance(meta.get("rom"), dict) else None
    )
    if not rom_sha256 and isinstance(meta.get("rom_sha256"), str):
        rom_sha256 = meta["rom_sha256"]
    rom_sha1 = (
        meta.get("rom_sha1")
        or meta.get("playable_sha1")
        or ((meta.get("rom") or {}).get("sha1") if isinstance(meta.get("rom"), dict) else None)
    )
    state_sha256 = meta.get("state_sha256")
    return (
        str(rom_sha256).strip().lower() if rom_sha256 else None,
        str(rom_sha1).strip().lower() if rom_sha1 else None,
        str(state_sha256).strip().lower() if state_sha256 else None,
    )


def require_matching_savestate(
    state_path: Path | str,
    *,
    rom_path: Path | str | None = None,
    rom_sha256: str | None = None,
    rom_sha1: str | None = None,
) -> dict[str, Any]:
    """Fail closed unless `state_path` has sidecar metadata matching the target ROM."""
    sp = Path(state_path)
    if not sp.is_file():
        raise FileNotFoundError(f"Savestate not found: {sp}")

    if rom_path is not None:
        rp = Path(rom_path)
        calc256, calc1 = _file_hashes(rp)
        rom_sha256 = rom_sha256 or calc256
        rom_sha1 = rom_sha1 or calc1

    target_256 = rom_sha256.strip().lower() if rom_sha256 else None
    target_1 = rom_sha1.strip().lower() if rom_sha1 else None
    if not target_256 and not target_1:
        raise ValueError("require_matching_savestate requires rom_path, rom_sha256, or rom_sha1")

    meta_path: Path | None = None
    meta: dict[str, Any] | None = None
    for cand in sidecar_candidates(sp):
        if cand.is_file():
            try:
                loaded = json.loads(cand.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise SavestateMismatchError(f"Unreadable savestate metadata {cand}: {exc}") from exc
            if isinstance(loaded, dict):
                meta_path = cand
                meta = loaded
                break

    if meta is None or meta_path is None:
        raise SavestateMismatchError(
            f"Refusing unprovenanced savestate {sp}: no sidecar ROM hash found. "
            "Cold-boot from a .srm battery save or stamp a savestate captured on this exact ROM build."
        )

    rec_256, rec_1, rec_state_256 = _extract_hashes(meta)
    if not rec_256 and not rec_1:
        raise SavestateMismatchError(
            f"Refusing savestate {sp}: sidecar {meta_path} lacks rom_sha256/rom_sha1."
        )

    matched = False
    if target_256 and rec_256:
        if rec_256 != target_256:
            raise SavestateMismatchError(
                f"Refusing cross-build savestate {sp}: recorded rom_sha256={rec_256[:16]} "
                f"!= target rom_sha256={target_256[:16]} (stale savestates bake old VRAM/WRAM)."
            )
        matched = True
    if target_1 and rec_1:
        if rec_1 != target_1:
            raise SavestateMismatchError(
                f"Refusing cross-build savestate {sp}: recorded rom_sha1={rec_1[:16]} "
                f"!= target rom_sha1={target_1[:16]} (stale savestates bake old VRAM/WRAM)."
            )
        matched = True
    if not matched:
        raise SavestateMismatchError(
            f"Refusing savestate {sp}: cannot compare recorded hashes ({rec_256}/{rec_1}) "
            f"against target ({target_256}/{target_1})."
        )

    if rec_state_256:
        actual_state_256 = hashlib.sha256(sp.read_bytes()).hexdigest()
        if actual_state_256 != rec_state_256:
            raise SavestateMismatchError(
                f"Refusing tampered/corrupted savestate {sp}: state_sha256 mismatch."
            )

    return meta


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
