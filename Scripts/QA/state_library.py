"""Per-room door-arrival LakeSnes state library keyed by room-data SHA.

Saves LakeSnes save states at room arrivals under:
  <library_dir>/states/<room_hex>/<door>/<room_data_sha>.lssf
  <library_dir>/states/<room_hex>/<door>/<room_data_sha>.json
  <library_dir>/states/index.json

Supports:
- Provenance tagging via Scripts/Agents/native_evidence.py
- Fast deterministic room-data SHA computation from ROM bytes (header, objects,
  sprites, and custom collision)
- Invalidation via `z3ed dungeon-room-diff --format=json` or direct room-SHA
  re-check against a new ROM
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterable

QA_DIR = Path(__file__).resolve().parent
AGENTS_DIR = QA_DIR.parent / "Agents"
if str(AGENTS_DIR) not in sys.path:
    sys.path.insert(0, str(AGENTS_DIR))

from native_evidence import (
    PROVENANCE_RANK,
    replace_sample_file,
    validate_provenance,
)

DEFAULT_Z3ED_CANDIDATES = (
    Path.home() / ".local/yaze/dev/current/z3ed",
    Path.home() / ".local/bin/z3ed",
)

# ALTTP / Oracle LoROM room-data table locations
ROOM_HEADER_TABLE_PTR_PC = 0x00B5DD
ROOM_HEADER_BANK_PC = 0x00B5E7
ROOM_HEADER_SIZE = 14

ROOM_OBJECT_TABLE_PTR_PC = 0x00874C
ROOM_SPRITE_TABLE_PTR_PC = 0x04C298
ROOM_SPRITE_BANK_DEFAULT = 0x09

CUSTOM_COLLISION_TABLE_PC = 0x128090  # $25:8090, 3-byte SNES pointer per room
MAX_OBJECT_STREAM_BYTES = 4096
MAX_SPRITE_STREAM_BYTES = 512
MAX_COLLISION_STREAM_BYTES = 8192


def snes_to_pc(snes_addr: int) -> int:
    """Convert a 24-bit LoROM SNES address to a PC file offset."""
    bank = (snes_addr >> 16) & 0x7F
    addr = snes_addr & 0xFFFF
    if addr < 0x8000:
        return -1
    return (bank * 0x8000) + (addr - 0x8000)


def _u16(rom: bytes, pc: int) -> int:
    if pc < 0 or pc + 2 > len(rom):
        return 0
    return int.from_bytes(rom[pc:pc + 2], "little")


def _u24(rom: bytes, pc: int) -> int:
    if pc < 0 or pc + 3 > len(rom):
        return 0
    return int.from_bytes(rom[pc:pc + 3], "little")


def _read_object_stream(rom: bytes, start_pc: int) -> bytes:
    """Read a room's 3-layer object stream + door list bounded by MAX_OBJECT_STREAM_BYTES."""
    if start_pc < 0 or start_pc >= len(rom):
        return b""
    # First 2 bytes are floor/layout header; then 3 layers each terminated by 0xFFFF,
    # optionally followed by a door list terminated by 0xFFFF (marked by 0xFFF0).
    pos = min(start_pc + 2, len(rom))
    end_limit = min(len(rom), start_pc + MAX_OBJECT_STREAM_BYTES)
    terminators = 0
    has_doors = False
    while pos + 2 <= end_limit and terminators < 3:
        word = int.from_bytes(rom[pos:pos + 2], "little")
        pos += 2
        if word == 0xFFFF:
            terminators += 1
        elif word == 0xFFF0:
            has_doors = True
            break
    if has_doors:
        while pos + 2 <= end_limit:
            word = int.from_bytes(rom[pos:pos + 2], "little")
            pos += 2
            if word == 0xFFFF:
                break
    return rom[start_pc:pos]


def _read_sprite_stream(rom: bytes, start_pc: int) -> bytes:
    """Read a room's sprite list (1-byte sort flag + 3-byte entries until 0xFF)."""
    if start_pc < 0 or start_pc >= len(rom):
        return b""
    pos = start_pc + 1
    end_limit = min(len(rom), start_pc + MAX_SPRITE_STREAM_BYTES)
    while pos < end_limit:
        if rom[pos] == 0xFF:
            pos += 1
            break
        pos += 3
    return rom[start_pc:min(pos, len(rom))]


def _read_custom_collision_stream(rom: bytes, start_pc: int) -> bytes:
    """Read a room's custom collision stream (offset:u16, count:u8, data...) until 0xFFFF."""
    if start_pc <= 0 or start_pc >= len(rom):
        return b""
    pos = start_pc
    end_limit = min(len(rom), start_pc + MAX_COLLISION_STREAM_BYTES)
    while pos + 2 <= end_limit:
        offset = int.from_bytes(rom[pos:pos + 2], "little")
        pos += 2
        if offset == 0xFFFF:
            break
        if pos >= end_limit:
            break
        length = rom[pos]
        pos += 1 + length
    return rom[start_pc:min(pos, len(rom))]


def room_data_sha_from_rom(rom_bytes: bytes, room_id: int) -> str:
    """Compute a deterministic 16-hex-char SHA-256 digest of a dungeon room's ROM data.

    Hashes the room's header, object/door stream, sprite stream, and custom
    collision stream directly from ROM bytes.
    """
    if not 0 <= room_id <= 0x1FF:
        raise ValueError(f"room_id out of range: {room_id}")

    hasher = hashlib.sha256()
    hasher.update(f"room:{room_id:03X}:".encode("ascii"))

    # 1. Room header
    hdr_table_addr = _u16(rom_bytes, ROOM_HEADER_TABLE_PTR_PC)
    hdr_bank = rom_bytes[ROOM_HEADER_BANK_PC] if ROOM_HEADER_BANK_PC < len(rom_bytes) else 0x04
    hdr_table_pc = snes_to_pc((hdr_bank << 16) | hdr_table_addr)
    hdr_ptr = _u16(rom_bytes, hdr_table_pc + room_id * 2)
    hdr_pc = snes_to_pc((hdr_bank << 16) | hdr_ptr)
    if 0 <= hdr_pc and hdr_pc + ROOM_HEADER_SIZE <= len(rom_bytes):
        hasher.update(b"H:")
        hasher.update(rom_bytes[hdr_pc:hdr_pc + ROOM_HEADER_SIZE])

    # 2. Room object/door stream
    obj_table_snes = _u24(rom_bytes, ROOM_OBJECT_TABLE_PTR_PC)
    obj_table_pc = snes_to_pc(obj_table_snes)
    obj_snes = _u24(rom_bytes, obj_table_pc + room_id * 3)
    obj_pc = snes_to_pc(obj_snes)
    hasher.update(b"O:")
    hasher.update(_read_object_stream(rom_bytes, obj_pc))

    # 3. Room sprite stream
    spr_table_addr = _u16(rom_bytes, ROOM_SPRITE_TABLE_PTR_PC)
    spr_table_pc = snes_to_pc((ROOM_SPRITE_BANK_DEFAULT << 16) | spr_table_addr)
    spr_addr = _u16(rom_bytes, spr_table_pc + room_id * 2)
    spr_pc = snes_to_pc((ROOM_SPRITE_BANK_DEFAULT << 16) | spr_addr)
    hasher.update(b"S:")
    hasher.update(_read_sprite_stream(rom_bytes, spr_pc))

    # 4. Custom collision stream (Oracle/ZSCustom)
    if CUSTOM_COLLISION_TABLE_PC + (room_id + 1) * 3 <= len(rom_bytes):
        col_snes = _u24(rom_bytes, CUSTOM_COLLISION_TABLE_PC + room_id * 3)
        if col_snes != 0:
            col_pc = snes_to_pc(col_snes)
            hasher.update(b"C:")
            hasher.update(_read_custom_collision_stream(rom_bytes, col_pc))

    return hasher.hexdigest()[:16]


def find_z3ed(explicit: Path | str | None = None) -> Path | None:
    if explicit is not None:
        candidate = Path(explicit)
        return candidate if candidate.is_file() else None
    for candidate in DEFAULT_Z3ED_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


def _parse_room_id(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            if text.lower().startswith("0x"):
                return int(text, 16)
            if text.startswith("$"):
                return int(text[1:], 16)
            return int(text, 16) if any(c in "abcdefABCDEF" for c in text) else int(text, 10)
        except ValueError:
            return None
    return None


def parse_room_diff_changed_rooms(payload: dict[str, Any]) -> set[int]:
    """Extract changed room IDs from `z3ed dungeon-room-diff --format=json` output."""
    changed: set[int] = set()
    if not isinstance(payload, dict):
        return changed

    # Handle flat list of changed room IDs
    for list_key in ("changed_rooms", "modified_rooms", "diff_rooms"):
        items = payload.get(list_key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    rid = _parse_room_id(item.get("room") or item.get("room_id") or item.get("id"))
                    if rid is not None:
                        changed.add(rid)
                else:
                    rid = _parse_room_id(item)
                    if rid is not None:
                        changed.add(rid)

    # Handle per-room diff entries
    for list_key in ("rooms", "diffs", "results"):
        items = payload.get(list_key)
        if not isinstance(items, list):
            continue
        for entry in items:
            if not isinstance(entry, dict):
                continue
            rid = _parse_room_id(entry.get("room") or entry.get("room_id") or entry.get("id"))
            if rid is None:
                continue
            is_changed = entry.get("changed")
            if is_changed is True:
                changed.add(rid)
                continue
            if is_changed is False:
                continue
            # Infer change from non-empty diff sections
            for field in (
                "objects", "sprites", "doors", "header", "custom_collision",
                "added", "removed", "moved", "changes", "data_changed", "render_changed",
            ):
                val = entry.get(field)
                if val:
                    changed.add(rid)
                    break

    # Handle single-room diff response
    single_rid = _parse_room_id(payload.get("room") or payload.get("room_id"))
    if single_rid is not None and (
        payload.get("changed") is True
        or any(payload.get(k) for k in ("changes", "objects", "sprites", "doors", "header", "custom_collision"))
    ):
        changed.add(single_rid)

    return changed


def run_dungeon_room_diff(
    baseline_rom: Path | str,
    current_rom: Path | str,
    *,
    rooms: Iterable[int] | None = None,
    z3ed_path: Path | str | None = None,
    timeout: int = 60,
) -> set[int]:
    """Run `z3ed dungeon-room-diff --format=json` and return changed room IDs."""
    z3ed = find_z3ed(z3ed_path)
    if z3ed is None:
        raise FileNotFoundError("z3ed binary not found for dungeon-room-diff")

    cmd = [
        str(z3ed),
        "dungeon-room-diff",
        f"--rom={Path(current_rom).resolve()}",
        f"--baseline={Path(baseline_rom).resolve()}",
        "--format=json",
    ]
    if rooms is not None:
        room_list = sorted({int(r) for r in rooms})
        if not room_list:
            return set()
        cmd.append("--rooms=" + ",".join(f"0x{r:02X}" for r in room_list))
    else:
        cmd.append("--all")

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"z3ed dungeon-room-diff failed (rc={proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
        )
    stdout = proc.stdout.strip()
    if not stdout:
        return set()
    # z3ed may emit log lines before JSON; locate the first '{'
    brace = stdout.find("{")
    if brace < 0:
        raise ValueError(f"z3ed dungeon-room-diff returned non-JSON output: {stdout[:200]}")
    payload = json.loads(stdout[brace:])
    return parse_room_diff_changed_rooms(payload)


def _sanitize_door(door: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(door or "default")).strip("_")
    return cleaned or "default"


class StateLibrary:
    """Manages per-room door-arrival LakeSnes save states keyed by room-data SHA."""

    def __init__(self, root_dir: Path | str) -> None:
        self.root_dir = Path(root_dir)
        self.states_dir = self.root_dir / "states"
        self.index_path = self.states_dir / "index.json"
        self._last_scene: tuple[int, int] | None = None

    def _load_index(self) -> dict[str, Any]:
        if not self.index_path.is_file():
            return {"schema": "oracle.state-library.v1", "entries": {}}
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"schema": "oracle.state-library.v1", "entries": {}}
        if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
            return {"schema": "oracle.state-library.v1", "entries": {}}
        return data

    def _save_index(self, index: dict[str, Any]) -> None:
        self.states_dir.mkdir(parents=True, exist_ok=True)
        index["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        replace_sample_file(
            self.index_path,
            (json.dumps(index, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        )

    @staticmethod
    def _entry_key(room: int, door: str, room_data_sha: str) -> str:
        return f"{room:03X}/{_sanitize_door(door)}/{room_data_sha}"

    def _state_paths(self, room: int, door: str, room_data_sha: str) -> tuple[Path, Path]:
        folder = self.states_dir / f"{room:03X}" / _sanitize_door(door)
        return folder / f"{room_data_sha}.lssf", folder / f"{room_data_sha}.json"

    def save_arrival(
        self,
        runtime: Any,
        *,
        room: int | None = None,
        door: str = "default",
        room_data_sha: str | None = None,
        rom_bytes: bytes | None = None,
        provenance: str = "natural",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Capture and index a LakeSnes save state at room arrival."""
        tag = validate_provenance(provenance)
        probe = runtime.probe() if hasattr(runtime, "probe") else {}
        actual_room = int(room if room is not None else probe.get("room", 0))

        if room_data_sha is None:
            if rom_bytes is None:
                raw_attr = getattr(runtime, "rom_bytes", None)
                if isinstance(raw_attr, (bytes, bytearray)):
                    rom_bytes = bytes(raw_attr)
                else:
                    rom_path = getattr(runtime, "rom_path", None)
                    if rom_path is not None and Path(rom_path).is_file():
                        rom_bytes = Path(rom_path).read_bytes()
            if rom_bytes is None:
                raise ValueError("save_arrival requires room_data_sha or rom_bytes / runtime.rom_path")
            room_data_sha = room_data_sha_from_rom(rom_bytes, actual_room)

        state_blob = runtime.save_state()
        if not isinstance(state_blob, (bytes, bytearray)) or not state_blob:
            raise ValueError("runtime.save_state() returned empty state")

        safe_door = _sanitize_door(door)
        lssf_path, meta_path = self._state_paths(actual_room, safe_door, room_data_sha)
        lssf_path.parent.mkdir(parents=True, exist_ok=True)
        replace_sample_file(lssf_path, bytes(state_blob))

        entry = {
            "schema": "oracle.state-library-entry.v1",
            "key": self._entry_key(actual_room, safe_door, room_data_sha),
            "room": actual_room,
            "room_hex": f"0x{actual_room:02X}",
            "door": safe_door,
            "room_data_sha": room_data_sha,
            "provenance": tag,
            "state_file": str(lssf_path.relative_to(self.states_dir)),
            "state_sha256": hashlib.sha256(state_blob).hexdigest(),
            "state_bytes": len(state_blob),
            "rom_sha256": hashlib.sha256(rom_bytes).hexdigest() if rom_bytes is not None else None,
            "scene": {
                "indoors": probe.get("indoors"),
                "area": probe.get("area"),
                "room": actual_room,
                "x": probe.get("x"),
                "y": probe.get("y"),
                "module": probe.get("module"),
            },
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        if metadata:
            entry["metadata"] = dict(metadata)

        replace_sample_file(
            meta_path,
            (json.dumps(entry, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        )
        index = self._load_index()
        index["entries"][entry["key"]] = entry
        self._save_index(index)
        return entry

    def lookup(
        self,
        room: int,
        *,
        door: str | None = None,
        room_data_sha: str | None = None,
        rom_bytes: bytes | None = None,
        allowed_provenance: tuple[str, ...] = ("natural", "fixture", "warp"),
    ) -> dict[str, Any] | None:
        """Find the best matching valid state for a room (preferring natural provenance)."""
        if room_data_sha is None and rom_bytes is not None:
            room_data_sha = room_data_sha_from_rom(rom_bytes, room)
        safe_door = _sanitize_door(door) if door is not None else None

        index = self._load_index()
        candidates: list[dict[str, Any]] = []
        for entry in index["entries"].values():
            if entry.get("room") != room:
                continue
            if safe_door is not None and entry.get("door") != safe_door:
                continue
            if room_data_sha is not None and entry.get("room_data_sha") != room_data_sha:
                continue
            prov = entry.get("provenance", "unknown")
            if prov not in allowed_provenance:
                continue
            lssf_path = self.states_dir / entry["state_file"]
            if not lssf_path.is_file():
                continue
            candidates.append(entry)

        if not candidates:
            return None
        # Prefer stricter provenance (natural < fixture < warp), then most recent save.
        candidates.sort(
            key=lambda e: (PROVENANCE_RANK.get(e.get("provenance", "unknown"), 99), e.get("saved_at", "")),
        )
        return candidates[0]

    def load_arrival(
        self,
        runtime: Any,
        room: int,
        *,
        door: str | None = None,
        room_data_sha: str | None = None,
        rom_bytes: bytes | None = None,
        allowed_provenance: tuple[str, ...] = ("natural", "fixture", "warp"),
    ) -> dict[str, Any] | None:
        """Load the best matching state into runtime after verifying its SHA-256."""
        entry = self.lookup(
            room,
            door=door,
            room_data_sha=room_data_sha,
            rom_bytes=rom_bytes,
            allowed_provenance=allowed_provenance,
        )
        if entry is None:
            return None
        lssf_path = self.states_dir / entry["state_file"]
        blob = lssf_path.read_bytes()
        digest = hashlib.sha256(blob).hexdigest()
        if entry.get("state_sha256") and digest != entry["state_sha256"]:
            raise ValueError(f"State file corrupted for {entry['key']}: sha256 mismatch")
        runtime.load_state(blob)
        return entry

    def on_room_arrival(
        self,
        runtime: Any,
        *,
        door: str = "default",
        rom_bytes: bytes | None = None,
        provenance: str = "natural",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Room-change hook: saves a state whenever Link arrives in a new indoor room."""
        probe = runtime.probe() if hasattr(runtime, "probe") else {}
        indoors = int(probe.get("indoors", 0))
        room = int(probe.get("room", 0))
        scene = (indoors, room)
        if indoors != 1:
            self._last_scene = scene
            return None
        if self._last_scene == scene:
            return None
        self._last_scene = scene
        return self.save_arrival(
            runtime,
            room=room,
            door=door,
            rom_bytes=rom_bytes,
            provenance=provenance,
            metadata=metadata,
        )

    def list_entries(self, *, room: int | None = None) -> list[dict[str, Any]]:
        index = self._load_index()
        entries = list(index["entries"].values())
        if room is not None:
            entries = [e for e in entries if e.get("room") == room]
        return sorted(entries, key=lambda e: (e.get("room", 0), e.get("door", ""), e.get("room_data_sha", "")))

    def invalidate_rooms(self, changed_rooms: Iterable[int]) -> list[dict[str, Any]]:
        """Drop all cached states for any room in changed_rooms."""
        targets = {int(r) for r in changed_rooms}
        if not targets:
            return []
        index = self._load_index()
        dropped: list[dict[str, Any]] = []
        keep: dict[str, Any] = {}
        for key, entry in index["entries"].items():
            if entry.get("room") in targets:
                dropped.append(entry)
                lssf_path = self.states_dir / entry["state_file"]
                meta_path = lssf_path.with_suffix(".json")
                lssf_path.unlink(missing_ok=True)
                meta_path.unlink(missing_ok=True)
            else:
                keep[key] = entry
        index["entries"] = keep
        self._save_index(index)
        return dropped

    def invalidate_for_rom(self, rom_bytes: bytes) -> list[dict[str, Any]]:
        """Drop all cached states whose room_data_sha no longer matches rom_bytes."""
        index = self._load_index()
        stale_rooms: set[int] = set()
        for entry in index["entries"].values():
            room = entry.get("room")
            if not isinstance(room, int):
                continue
            current_sha = room_data_sha_from_rom(rom_bytes, room)
            if entry.get("room_data_sha") != current_sha:
                stale_rooms.add(room)
        return self.invalidate_rooms(stale_rooms)

    def invalidate_from_room_diff(
        self,
        baseline_rom: Path | str,
        current_rom: Path | str,
        *,
        z3ed_path: Path | str | None = None,
        rooms: Iterable[int] | None = None,
    ) -> dict[str, Any]:
        """Run `z3ed dungeon-room-diff` and invalidate cached states for changed rooms."""
        if rooms is None:
            indexed_rooms = {e["room"] for e in self.list_entries() if isinstance(e.get("room"), int)}
            rooms = indexed_rooms if indexed_rooms else None
        changed = run_dungeon_room_diff(
            baseline_rom,
            current_rom,
            rooms=rooms,
            z3ed_path=z3ed_path,
        )
        dropped = self.invalidate_rooms(changed)
        return {
            "changed_rooms": sorted(changed),
            "dropped_count": len(dropped),
            "dropped": dropped,
        }
