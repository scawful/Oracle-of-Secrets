"""Earned savestate checkpoint bank keyed by (base_rom_sha256, checkpoint_name).

Each checkpoint stores `<name>.mss` plus `<name>.json` metadata containing:
  rom_sha256, area, room, game_state, created_at_utc, wram_sha256

Lookups verify that the metadata `rom_sha256` matches the running ROM SHA-256
and never silently return a stale savestate from another build.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REQUIRED_META_KEYS = (
    "rom_sha256",
    "area",
    "room",
    "game_state",
    "created_at_utc",
    "wram_sha256",
)
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class CheckpointError(ValueError):
    """Invalid checkpoint identifier, metadata, or payload."""


class CheckpointMismatchError(CheckpointError):
    """Existing checkpoint belongs to a different ROM build (`rom_sha256`)."""


@dataclass(frozen=True)
class CheckpointEntry:
    name: str
    rom_sha256: str
    mss_path: Path
    meta_path: Path
    metadata: dict[str, Any]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_sha256(value: str) -> str:
    if not isinstance(value, str):
        raise CheckpointError(f"rom_sha256 must be a string, got {value!r}")
    norm = value.strip().lower()
    if not _SHA256_RE.match(norm):
        raise CheckpointError(f"invalid SHA-256 digest: {value!r}")
    return norm


def safe_checkpoint_name(name: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise CheckpointError("checkpoint name must be a non-empty string")
    cleaned = name.strip()
    if cleaned in (".", "..") or not _SAFE_NAME_RE.match(cleaned):
        raise CheckpointError(f"unsafe checkpoint name {name!r}; allowed [A-Za-z0-9._-]+")
    return cleaned


def checkpoint_name_for_load(load_args: dict[str, Any]) -> str:
    """Compute a deterministic checkpoint name from a scene's `load` arguments."""
    h = hashlib.sha256()
    srm = load_args.get("srm")
    if srm is not None:
        srm_path = Path(srm)
        if srm_path.is_file():
            h.update(b"srm-bytes:")
            h.update(srm_path.read_bytes())
        else:
            h.update(b"srm-path:")
            h.update(str(srm_path).encode("utf-8"))
    for fixture in load_args.get("fixtures") or ():
        fx_path = Path(fixture)
        if fx_path.is_file():
            h.update(b"fx-bytes:")
            h.update(fx_path.read_bytes())
        else:
            h.update(b"fx-path:")
            h.update(str(fx_path).encode("utf-8"))
    if "entrance" in load_args and load_args["entrance"] is not None:
        h.update(f"entrance:{int(load_args['entrance'])}".encode("utf-8"))
    return f"load-{h.hexdigest()[:16]}"


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_bytes(data)
    tmp.replace(target)


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    _atomic_write_bytes(target, text.encode("utf-8"))


class CheckpointBank:
    """Directory-backed bank of earned savestates keyed by (rom_sha256, name)."""

    def __init__(self, root: Path | str):
        self.root = Path(root)

    def slot_dir(self, base_rom_sha256: str) -> Path:
        return self.root / normalize_sha256(base_rom_sha256)

    def paths_for(self, base_rom_sha256: str, checkpoint_name: str) -> tuple[Path, Path]:
        name = safe_checkpoint_name(checkpoint_name)
        folder = self.slot_dir(base_rom_sha256)
        return folder / f"{name}.mss", folder / f"{name}.json"

    def save(
        self,
        base_rom_sha256: str,
        checkpoint_name: str,
        *,
        mss_bytes: bytes | None = None,
        mss_src: Path | None = None,
        area: int,
        room: int,
        game_state: int,
        wram_sha256: str,
        created_at_utc: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> CheckpointEntry:
        """Persist `<name>.mss` + `<name>.json` atomically for `(base_rom_sha256, checkpoint_name)`."""
        rom_sha = normalize_sha256(base_rom_sha256)
        wram_sha = normalize_sha256(wram_sha256)
        name = safe_checkpoint_name(checkpoint_name)
        if (mss_bytes is None) == (mss_src is None):
            raise CheckpointError("provide exactly one of mss_bytes or mss_src")
        if mss_src is not None:
            src = Path(mss_src)
            if not src.is_file() or src.stat().st_size == 0:
                raise CheckpointError(f"missing or empty savestate source: {src}")
            payload = src.read_bytes()
        else:
            if not mss_bytes:
                raise CheckpointError("mss_bytes must be non-empty")
            payload = bytes(mss_bytes)

        mss_path, meta_path = self.paths_for(rom_sha, name)
        stamp = created_at_utc or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        meta: dict[str, Any] = {
            "checkpoint": name,
            "rom_sha256": rom_sha,
            "area": int(area),
            "room": int(room),
            "game_state": int(game_state),
            "created_at_utc": stamp,
            "wram_sha256": wram_sha,
        }
        if extra:
            for key, value in extra.items():
                if key not in REQUIRED_META_KEYS and key != "checkpoint":
                    meta[key] = value
        _atomic_write_bytes(mss_path, payload)
        _atomic_write_json(meta_path, meta)
        return CheckpointEntry(
            name=name,
            rom_sha256=rom_sha,
            mss_path=mss_path,
            meta_path=meta_path,
            metadata=meta,
        )

    def _validate_pair(
        self, want_sha: str, name: str, mss_path: Path, meta_path: Path
    ) -> tuple[CheckpointEntry | None, str]:
        if not meta_path.is_file() and not mss_path.is_file():
            return None, "missing"
        if not meta_path.is_file():
            return None, f"missing metadata {meta_path.name}"
        if not mss_path.is_file() or mss_path.stat().st_size == 0:
            return None, f"missing or empty savestate {mss_path.name}"
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return None, f"corrupt metadata: {exc}"
        if not isinstance(meta, dict):
            return None, "corrupt metadata: not a JSON object"
        missing_keys = [k for k in REQUIRED_META_KEYS if k not in meta]
        if missing_keys:
            return None, f"corrupt metadata: missing keys {missing_keys}"
        got_sha = str(meta.get("rom_sha256", "")).strip().lower()
        if got_sha != want_sha:
            return None, f"rom_sha256 mismatch: expected {want_sha}, got {got_sha or '<empty>'}"
        recorded_name = meta.get("checkpoint")
        if recorded_name is not None and recorded_name != name:
            return None, f"checkpoint name mismatch: expected {name!r}, got {recorded_name!r}"
        return (
            CheckpointEntry(
                name=name,
                rom_sha256=want_sha,
                mss_path=mss_path,
                meta_path=meta_path,
                metadata=meta,
            ),
            "hit",
        )

    def explain_lookup(
        self, base_rom_sha256: str, checkpoint_name: str
    ) -> tuple[CheckpointEntry | None, str]:
        """Look up `(base_rom_sha256, checkpoint_name)` and explain hits or misses."""
        want_sha = normalize_sha256(base_rom_sha256)
        name = safe_checkpoint_name(checkpoint_name)

        # 1. Exact keyed directory `<root>/<rom_sha256>/<name>.{mss,json}`
        mss_path, meta_path = self.paths_for(want_sha, name)
        entry, reason = self._validate_pair(want_sha, name, mss_path, meta_path)
        if entry is not None or reason != "missing":
            return entry, reason

        # 2. Flat directory fallback `<root>/<name>.{mss,json}` (still enforces rom_sha256!)
        flat_mss = self.root / f"{name}.mss"
        flat_meta = self.root / f"{name}.json"
        entry, reason = self._validate_pair(want_sha, name, flat_mss, flat_meta)
        if entry is not None or reason != "missing":
            return entry, reason

        # 3. Report if a stale checkpoint for the same name exists under another ROM SHA-256.
        if self.root.is_dir():
            for child in sorted(self.root.iterdir()):
                if not child.is_dir() or child.name == want_sha:
                    continue
                other_meta = child / f"{name}.json"
                other_mss = child / f"{name}.mss"
                if other_meta.is_file() or other_mss.is_file():
                    other_sha = child.name
                    if other_meta.is_file():
                        try:
                            raw = json.loads(other_meta.read_text(encoding="utf-8"))
                            if isinstance(raw, dict) and raw.get("rom_sha256"):
                                other_sha = str(raw["rom_sha256"]).strip().lower()
                        except (OSError, json.JSONDecodeError):
                            pass
                    return None, f"rom_sha256 mismatch: expected {want_sha}, found stale build {other_sha}"

        return None, "missing"

    def lookup(
        self, base_rom_sha256: str, checkpoint_name: str, *, strict: bool = False
    ) -> CheckpointEntry | None:
        """Return matching `CheckpointEntry` or `None` on miss.

        When `strict=True`, raises `CheckpointMismatchError` if a checkpoint with
        a non-matching `rom_sha256` exists (never silently loads a stale build).
        """
        entry, reason = self.explain_lookup(base_rom_sha256, checkpoint_name)
        if entry is not None:
            return entry
        if strict and reason.startswith("rom_sha256 mismatch"):
            raise CheckpointMismatchError(reason)
        return None

    def list_entries(self, base_rom_sha256: str | None = None) -> list[CheckpointEntry]:
        if not self.root.is_dir():
            return []
        entries: list[CheckpointEntry] = []
        if base_rom_sha256 is not None:
            want_sha = normalize_sha256(base_rom_sha256)
            dirs = [self.slot_dir(want_sha)]
        else:
            dirs = [p for p in sorted(self.root.iterdir()) if p.is_dir()]
        for folder in dirs:
            if not folder.is_dir():
                continue
            for meta_path in sorted(folder.glob("*.json")):
                name = meta_path.stem
                mss_path = meta_path.with_suffix(".mss")
                sha = base_rom_sha256 or folder.name
                if not _SHA256_RE.match(sha.lower()):
                    continue
                entry, _ = self._validate_pair(sha.lower(), name, mss_path, meta_path)
                if entry is not None:
                    entries.append(entry)
        return entries

    def prune_other_builds(self, keep_rom_sha256: str) -> int:
        keep_sha = normalize_sha256(keep_rom_sha256)
        if not self.root.is_dir():
            return 0
        removed = 0
        for child in list(self.root.iterdir()):
            if child.is_dir() and _SHA256_RE.match(child.name.lower()) and child.name.lower() != keep_sha:
                shutil.rmtree(child)
                removed += 1
        return removed
