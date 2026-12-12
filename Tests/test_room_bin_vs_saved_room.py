#!/usr/bin/env python3
"""No bin-only room geometry: in-play room object streams vs the saved Yaze room.

Why this exists (scawful, 2026-12-06): D4 room $26 shipped five hidden rim walls
that lived only in ``Data/Rooms/d4_water/26-low.bin`` / ``26-high.bin`` (added by
c93cb8c83, removed from play by e2404f215). Yaze never drew them, so nobody could
see or edit them. ``D4Water_SelectObjects`` swaps the room object stream for rooms
$25/$26/$37 at runtime from ``incbin``-ed files, so the saved room and the stream
the game actually plays can silently diverge. AFS ``memory/agent_rules.md`` §1(f).

What it does (read-only: never writes a ROM, room, bin or project file):

1. Re-creates every runtime-swapped object stream exactly as
   ``Dungeons/d4_water_control.asm`` emits it: each ``D4Water<room><state>:``
   label is expanded from its ``incbin "file":$a..$b`` ranges (end exclusive,
   like asar) and literal ``db`` patches, so skipped byte ranges and patched
   bytes are honoured.
2. Decodes the emitted stream the way the game and Yaze do (Type 1/2/3 3-byte
   records, 5-byte ``$F7`` expanded records, ``FF FF`` list terminators,
   ``F0 FF`` door list) into ``(layer, id, x, y, size)``.
3. Lists the saved room objects for the same room with
   ``z3ed dungeon-list-objects`` (what Yaze shows) from the saved project ROM.
4. Fails with a readable list of every in-play object that the saved room does
   not have, unless it is in ``Tests/progression/room_bin_allowlist.json``.

Doors are not compared: ``dungeon-list-objects`` does not report them.

Environment (all optional):
  OOS_SAVED_ROOM_ROM          saved Yaze room ROM (default: the live .yazeproj/rom)
  OOS_ROOM_BIN_ROOT           tree holding Dungeons/*.asm and the bins (default:
                              this repo); lets a past revision be checked from a
                              ``git archive`` extract without touching this tree
  OOS_ROOM_BIN_ALLOWLIST      allowlist JSON override
  OOS_ROOM_BIN_REQUIRE_SAVED  =1 turns "saved ROM / z3ed unavailable" from a
                              skip into a failure (use where the ROM exists)
  OOS_Z3ED_BIN                z3ed binary (default: oracle_render.resolve_tool)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from typing import Iterable, NamedTuple

REPO = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get("OOS_ROOM_BIN_ROOT") or REPO)
ALLOWLIST_PATH = Path(
    os.environ.get("OOS_ROOM_BIN_ALLOWLIST") or REPO / "Tests" / "progression" / "room_bin_allowlist.json"
)
LIVE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
SAVED_ROM = Path(os.environ.get("OOS_SAVED_ROOM_ROM") or LIVE_ROM)
REQUIRE_SAVED = os.environ.get("OOS_ROOM_BIN_REQUIRE_SAVED") == "1"

# asm files that own runtime-swapped room object streams. Add a file here when a
# new system starts swapping room streams; the label pattern below decides which
# labels count as object streams.
STREAM_ASM_FILES = ("Dungeons/d4_water_control.asm",)
STREAM_STATES = ("Low", "High", "Closed", "Drained")
_LABEL_AT_COL0 = re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*):\s*(.*)$")
_STREAM_LABEL = re.compile(r"^D4Water([0-9A-Fa-f]{2})([A-Za-z]+)$")
_INCBIN = re.compile(
    r'^incbin\s+"([^"]+)"(?:\s*:\s*([$0-9A-Za-xX]+)\s*\.\.\s*([$0-9A-Za-xX]+))?\s*$', re.IGNORECASE
)
_DB = re.compile(r"^db\s+(.+)$", re.IGNORECASE)
_UNSUPPORTED_DATA = re.compile(
    r"^(dw|dl|dd|dq|fill|fillbyte|fillword|skip|pad|padbyte|padword|table|base|org)\b", re.IGNORECASE
)

PC_ROOM_OBJ_PTRS = 0x0F8000  # LoROM PC offset of the 3-byte room object pointer table
EXPANDED_OPCODE = 0xF7


class RoomObj(NamedTuple):
    layer: int
    id: int
    x: int
    y: int
    size: int
    expanded: tuple[int, int] | None = None  # (expanded_id, flags) for $F7 records

    def label(self) -> str:
        suffix = f" expanded=0x{self.expanded[0]:03X}/f{self.expanded[1]:X}" if self.expanded else ""
        return f"layer {self.layer}  id 0x{self.id:03X}  ({self.x},{self.y})  size {self.size}{suffix}"


class DecodedStream(NamedTuple):
    header: bytes
    objects: list[RoomObj]
    doors: list[tuple[int, int]]
    consumed: int


def decode_object_stream(data: bytes, *, expanded_records: bool = True) -> DecodedStream:
    """Decode a room object stream (2 header bytes, up to 3 object lists, door list).

    Mirrors yaze ``Room::ParseObjectsFromBytes`` / ``RoomObject::DecodeObjectFromBytes``.
    """
    if len(data) < 2:
        raise ValueError(f"object stream shorter than its 2-byte header ({len(data)} bytes)")
    header = bytes(data[:2])
    pos = 2
    layer = 0
    door = False
    objects: list[RoomObj] = []
    doors: list[tuple[int, int]] = []
    while pos + 1 < len(data):
        b1, b2 = data[pos], data[pos + 1]
        if b1 == 0xFF and b2 == 0xFF:
            pos += 2
            layer += 1
            door = False
            if layer == 3:
                break
            continue
        if b1 == 0xF0 and b2 == 0xFF:
            pos += 2
            door = True
            continue
        if door:
            doors.append((b1, b2))
            pos += 2
            continue
        if pos + 2 >= len(data):
            break
        b3 = data[pos + 2]
        if expanded_records and b1 < 0xFC and b3 == EXPANDED_OPCODE:
            if pos + 4 >= len(data):
                break
            b4, b5 = data[pos + 3], data[pos + 4]
            pos += 5
            objects.append(
                RoomObj(
                    layer,
                    b3,
                    (b1 & 0xFC) >> 2,
                    (b2 & 0xFC) >> 2,
                    ((b1 & 0x03) << 2) | (b2 & 0x03),
                    (b4 | ((b5 & 0x0F) << 8), (b5 >> 4) & 0x0F),
                )
            )
            continue
        pos += 3
        if b1 >= 0xFC:  # Type 2: 111111xx xxxxyyyy yyiiiiii
            objects.append(
                RoomObj(
                    layer,
                    (b3 & 0x3F) | 0x100,
                    ((b2 & 0xF0) >> 4) | ((b1 & 0x03) << 4),
                    ((b2 & 0x0F) << 2) | ((b3 & 0xC0) >> 6),
                    0,
                )
            )
        elif b3 >= 0xF8:  # Type 3: xxxxxxii yyyyyyii 11111iii
            objects.append(
                RoomObj(
                    layer,
                    (b3 << 4) | 0x80 | (((b2 & 0x03) << 2) + (b1 & 0x03)),
                    (b1 & 0xFC) >> 2,
                    (b2 & 0xFC) >> 2,
                    ((b1 & 0x03) << 2) | (b2 & 0x03),
                )
            )
        else:  # Type 1: xxxxxxss yyyyyyss iiiiiiii
            objects.append(RoomObj(layer, b3, (b1 & 0xFC) >> 2, (b2 & 0xFC) >> 2, ((b1 & 0x03) << 2) | (b2 & 0x03)))
    return DecodedStream(header, objects, doors, pos)


# --------------------------------------------------------------------------
# Emitted streams: what d4_water_control.asm actually puts in the ROM
# --------------------------------------------------------------------------


class EmittedStream(NamedTuple):
    label: str
    room: int
    state: str
    data: bytes | None  # None when a referenced file is absent (build-generated)
    sources: tuple[str, ...]
    unavailable: str | None = None


class StreamError(ValueError):
    pass


def _number(token: str, *, where: str) -> int:
    t = token.strip()
    if t.startswith("$"):
        return int(t[1:], 16)
    if t.lower().startswith("0x"):
        return int(t, 16)
    if re.fullmatch(r"[0-9]+", t):
        return int(t)
    raise StreamError(f"{where}: unsupported number/expression {token!r}")


def _strip_comment(line: str) -> str:
    in_quote = False
    for i, ch in enumerate(line):
        if ch == '"':
            in_quote = not in_quote
        elif ch == ";" and not in_quote:
            return line[:i]
    return line


def emit_streams(asm_text: str, root: Path, *, asm_name: str = "asm") -> list[EmittedStream]:
    """Expand every ``D4Water<room><state>:`` stream block into the bytes it emits."""
    streams: list[EmittedStream] = []
    current: dict | None = None

    def close() -> None:
        nonlocal current
        if current is None:
            return
        streams.append(
            EmittedStream(
                current["label"],
                current["room"],
                current["state"],
                None if current["unavailable"] else bytes(current["data"]),
                tuple(current["sources"]),
                current["unavailable"],
            )
        )
        current = None

    def directive(text: str, lineno: int) -> None:
        text = text.strip()
        if not text or current is None:
            return
        where = f"{asm_name}:{lineno} ({current['label']})"
        m = _INCBIN.match(text)
        if m:
            rel, a, b = m.groups()
            if rel not in current["sources"]:
                current["sources"].append(rel)
            path = root / rel
            if not path.is_file():
                current["unavailable"] = f"{rel} is missing (build-generated?)"
                return
            blob = path.read_bytes()
            if a is not None:
                start, end = _number(a, where=where), _number(b, where=where)
                if not 0 <= start <= end <= len(blob):
                    raise StreamError(f"{where}: incbin range ${start:X}..${end:X} outside {rel} (${len(blob):X} bytes)")
                blob = blob[start:end]
            current["data"].extend(blob)
            return
        m = _DB.match(text)
        if m:
            for tok in m.group(1).split(","):
                value = _number(tok, where=where)
                if not 0 <= value <= 0xFF:
                    raise StreamError(f"{where}: db value {tok.strip()!r} is not a byte")
                current["data"].append(value)
            return
        if _UNSUPPORTED_DATA.match(text):
            raise StreamError(f"{where}: unsupported data directive inside an object stream: {text!r}")
        # assert/warnpc/print/macro calls/code after the data: nothing emitted.

    for lineno, raw in enumerate(asm_text.splitlines(), 1):
        line = _strip_comment(raw).rstrip()
        if not line.strip():
            continue
        m = _LABEL_AT_COL0.match(line)
        if m:
            close()
            label, rest = m.groups()
            sm = _STREAM_LABEL.match(label)
            if sm and not sm.group(2).endswith("Collision"):
                if sm.group(2) not in STREAM_STATES:
                    raise StreamError(
                        f"{asm_name}:{lineno}: unrecognised object-stream state {sm.group(2)!r} on {label}; "
                        f"teach {Path(__file__).name} STREAM_STATES about it"
                    )
                current = {
                    "label": label,
                    "room": int(sm.group(1), 16),
                    "state": sm.group(2),
                    "data": bytearray(),
                    "sources": [],
                    "unavailable": None,
                }
                directive(rest, lineno)
            continue
        directive(line, lineno)
    close()
    return streams


def emitted_streams(root: Path = ROOT, asm_files: Iterable[str] = STREAM_ASM_FILES) -> list[EmittedStream]:
    out: list[EmittedStream] = []
    for rel in asm_files:
        path = root / rel
        if not path.is_file():
            raise FileNotFoundError(f"stream asm missing: {path}")
        out.extend(emit_streams(path.read_text(encoding="utf-8", errors="replace"), root, asm_name=rel))
    return out


# --------------------------------------------------------------------------
# Saved room (what Yaze shows)
# --------------------------------------------------------------------------


def resolve_z3ed() -> str | None:
    explicit = os.environ.get("OOS_Z3ED_BIN")
    if explicit:
        return shutil.which(explicit)
    try:
        sys.path.insert(0, str(REPO / "Scripts" / "Tools"))
        import oracle_render  # type: ignore

        return str(oracle_render.resolve_tool(None))
    except Exception:
        local = Path.home() / ".local" / "bin" / "z3ed"
        return shutil.which("z3ed") or (str(local) if os.access(local, os.X_OK) else None)
    finally:
        if sys.path and sys.path[0] == str(REPO / "Scripts" / "Tools"):
            sys.path.pop(0)


def saved_room_objects(z3ed: str, rom: Path, room: int) -> list[RoomObj]:
    proc = subprocess.run(
        [z3ed, "dungeon-list-objects", f"--rom={rom}", f"--room=0x{room:02X}", "--format=json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"z3ed dungeon-list-objects room 0x{room:02X} failed ({proc.returncode}): {proc.stderr.strip()[:300]}")
    doc = json.loads(proc.stdout[proc.stdout.index("{"):])["Dungeon Room Objects"]
    if doc.get("status") != "success" or doc.get("room_id") != room:
        raise RuntimeError(f"z3ed room 0x{room:02X}: unexpected reply {doc.get('status')!r} room_id={doc.get('room_id')!r}")
    objects: list[RoomObj] = []
    for item in doc["objects"]:
        expanded = None
        if item.get("is_expanded"):
            exp_id = item["expanded_id"]
            exp_id = int(exp_id, 16) if isinstance(exp_id, str) else int(exp_id)
            flags = item.get("expanded_flags", 0)
            flags = int(flags, 16) if isinstance(flags, str) else int(flags)
            expanded = (exp_id, flags)
        objects.append(
            RoomObj(int(item["layer"]), int(item["id"]), int(item["x"]), int(item["y"]), int(item["size"]), expanded)
        )
    if len(objects) != doc.get("total_objects"):
        raise RuntimeError(f"z3ed room 0x{room:02X}: total_objects {doc.get('total_objects')} != {len(objects)} listed")
    return objects


def _snes_to_pc(addr: int) -> int:
    bank, off = (addr >> 16) & 0xFF, addr & 0xFFFF
    if off < 0x8000:
        raise ValueError(f"unmapped LoROM address ${addr:06X}")
    return ((bank & 0x7F) << 15) | (off & 0x7FFF)


def native_saved_room_objects(rom: bytes, room: int) -> list[RoomObj]:
    """Decoder cross-check only: read the saved room stream straight from the ROM."""
    ptr = int.from_bytes(rom[PC_ROOM_OBJ_PTRS + room * 3 : PC_ROOM_OBJ_PTRS + room * 3 + 3], "little")
    return decode_object_stream(rom[_snes_to_pc(ptr) :]).objects


# --------------------------------------------------------------------------
# Allowlist
# --------------------------------------------------------------------------


class AllowEntry(NamedTuple):
    """One allowlisted in-play object (a group in the JSON expands to one per object)."""

    group: str
    room: int
    state: str  # a stream state or "*"
    obj: RoomObj
    needs_ruling: bool
    ruling: str | None
    reason: str


def _int(value) -> int:
    return value if isinstance(value, int) else int(str(value), 0)


def load_allowlist(path: Path = ALLOWLIST_PATH) -> list[AllowEntry]:
    """Load ``room_bin_allowlist.json`` (schema 1).

    Each group: ``id, room, state, reason, needs_ruling, ruling`` plus
    ``objects: [[layer, id, x, y, size], ...]``. A listed object is one slot, so a
    repeated row allowlists a repeated object.
    """
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema") != 1:
        raise ValueError(f"{path}: unsupported schema {doc.get('schema')!r}")
    entries: list[AllowEntry] = []
    for i, g in enumerate(doc["groups"]):
        where = f"{path.name} groups[{i}]"
        for key in ("id", "room", "state", "reason", "needs_ruling", "objects"):
            if key not in g:
                raise ValueError(f"{where}: missing {key!r}")
        for row in g["objects"]:
            if len(row) != 5:
                raise ValueError(f"{where}: object rows are [layer, id, x, y, size], got {row!r}")
            layer, oid, x, y, size = (_int(v) for v in row)
            entries.append(
                AllowEntry(
                    g["id"],
                    _int(g["room"]),
                    g["state"],
                    RoomObj(layer, oid, x, y, size),
                    bool(g["needs_ruling"]),
                    g.get("ruling"),
                    str(g["reason"]),
                )
            )
    return entries


# --------------------------------------------------------------------------
# The comparison
# --------------------------------------------------------------------------


class Finding(NamedTuple):
    stream: EmittedStream
    missing: list[RoomObj]
    near: dict[RoomObj, RoomObj]  # missing object -> saved object at same id/layer/x/y


def bin_only_objects(in_play: list[RoomObj], saved: list[RoomObj]) -> list[RoomObj]:
    """Objects in ``in_play`` beyond what ``saved`` provides (count-aware, order kept)."""
    budget = Counter(saved)
    missing: list[RoomObj] = []
    for obj in in_play:
        if budget[obj] > 0:
            budget[obj] -= 1
        else:
            missing.append(obj)
    return missing


def apply_allowlist(
    stream: EmittedStream, missing: list[RoomObj], allow: list[AllowEntry]
) -> tuple[list[RoomObj], Counter]:
    """Return (still-missing, used-allow-slots keyed by entry index)."""
    free = {i for i, a in enumerate(allow) if a.room == stream.room and a.state in (stream.state, "*")}
    used: Counter = Counter()
    remaining: list[RoomObj] = []
    for obj in missing:
        hit = next((i for i in sorted(free) if allow[i].obj == obj), None)
        if hit is None:
            remaining.append(obj)
        else:
            free.discard(hit)
            used[hit] += 1
    return remaining, used


def format_findings(findings: list[Finding], saved_rom: Path) -> str:
    lines = [
        "Bin-only room geometry: in-play object streams contain objects the saved Yaze room does not have.",
        f"Saved room source: {saved_rom}",
        "",
    ]
    for f in findings:
        s = f.stream
        lines.append(
            f"  {s.label}  (room ${s.room:02X}, state {s.state}; "
            f"{', '.join(s.sources) or 'no incbin'})  -- {len(f.missing)} object(s) not in the saved room:"
        )
        for obj in f.missing:
            near = f.near.get(obj)
            hint = f"   [saved room has the same id/position with size {near.size}]" if near else ""
            lines.append(f"      {obj.label()}{hint}")
    lines += [
        "",
        "Yaze cannot show or edit these. Add them to the saved room (Yaze Save, reopen, Build) or drop them",
        "from the stream. Do not allowlist without scawful's ruling: "
        f"{ALLOWLIST_PATH.relative_to(REPO) if ALLOWLIST_PATH.is_relative_to(REPO) else ALLOWLIST_PATH}",
    ]
    return "\n".join(lines)


def find_bin_only(
    streams: list[EmittedStream], saved_by_room: dict[int, list[RoomObj]], allow: list[AllowEntry]
) -> tuple[list[Finding], Counter, list[EmittedStream]]:
    findings: list[Finding] = []
    used_total: Counter = Counter()
    unavailable: list[EmittedStream] = []
    for s in streams:
        if s.data is None:
            unavailable.append(s)
            continue
        in_play = decode_object_stream(s.data).objects
        saved = saved_by_room[s.room]
        remaining, used = apply_allowlist(s, bin_only_objects(in_play, saved), allow)
        used_total.update(used)
        if remaining:
            near = {}
            for obj in remaining:
                for cand in saved:
                    if (cand.layer, cand.id, cand.x, cand.y) == (obj.layer, obj.id, obj.x, obj.y):
                        near[obj] = cand
                        break
            findings.append(Finding(s, remaining, near))
    return findings, used_total, unavailable


# --------------------------------------------------------------------------
# Tests
# --------------------------------------------------------------------------


class DecoderUnitTests(unittest.TestCase):
    """Offline checks of the stream decoder against hand-encoded records."""

    def test_type1_type2_type3_and_lists(self) -> None:
        stream = bytes.fromhex(
            "0000"  # header
            "6376c0"  # list 0: T1 0xC0 (24,29) size 14
            "ff0a44"  # list 0: T2 0x104 (48,41)
            "0408f8"  # list 0: T3 0xF80 (1,2) size 0
            "ffff"  # end list 0
            "5c80c4"  # list 1: T1 0xC4 (23,32) size 0
            "ffff"  # end list 1
            "6376d9"  # list 2: T1 0xD9 (24,29) size 14
            "f0ff"  # door list (inside list 2, as in ParseObjectsFromBytes)
            "2400"
            "ffff"  # end of door list / list 2
        )
        dec = decode_object_stream(stream)
        self.assertEqual(
            dec.objects,
            [
                RoomObj(0, 0xC0, 24, 29, 14),
                RoomObj(0, 0x104, 48, 41, 0),
                RoomObj(0, 0xF80, 1, 2, 0),
                RoomObj(1, 0xC4, 23, 32, 0),
                RoomObj(2, 0xD9, 24, 29, 14),
            ],
        )
        self.assertEqual(dec.doors, [(0x24, 0x00)])
        self.assertEqual(dec.consumed, len(stream))

    def test_type2_with_f7_third_byte_stays_three_bytes(self) -> None:
        stream = bytes.fromhex("0000" "fc00f7" "ffff" "ffff" "ffff")
        dec = decode_object_stream(stream)
        self.assertEqual(dec.objects, [RoomObj(0, 0x137, 0, 3, 0)])

    def test_expanded_five_byte_record(self) -> None:
        stream = bytes.fromhex("0000" "0c10f7" "2a" "21" "ffff" "ffff" "ffff")
        dec = decode_object_stream(stream)
        self.assertEqual(len(dec.objects), 1)
        obj = dec.objects[0]
        self.assertEqual((obj.layer, obj.x, obj.y), (0, 3, 4))
        self.assertEqual(obj.expanded, (0x12A, 2))
        vanilla = decode_object_stream(stream, expanded_records=False)
        self.assertEqual(vanilla.objects[0].id, 0xF7)

    def test_rim_wall_records_from_the_ruling(self) -> None:
        # readfile3 values asserted by e2404f215 (little-endian), room $26 offsets $128..$134.
        recs = {
            0x6196C0: RoomObj(0, 0x061, 48, 37, 2),
            0x01A6B0: RoomObj(0, 0x001, 44, 41, 2),
            0x61A1C0: RoomObj(0, 0x061, 48, 40, 1),
            0x440AFF: RoomObj(0, 0x104, 48, 41, 0),
            0x468AFE: RoomObj(0, 0x106, 40, 41, 0),
        }
        for value, expected in recs.items():
            dec = decode_object_stream(b"\x00\x00" + value.to_bytes(3, "little") + b"\xff\xff\xff\xff\xff\xff")
            self.assertEqual(dec.objects, [expected], hex(value))


class EmitterUnitTests(unittest.TestCase):
    def _emit(self, asm: str, files: dict[str, bytes]) -> list[EmittedStream]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel, blob in files.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_bytes(blob)
            return emit_streams(asm, root)

    def test_incbin_ranges_end_exclusive_and_db_patch(self) -> None:
        asm = (
            'D4Water26Low:\n'
            '  assert filesize("a.bin") == 8\n'
            '  incbin "a.bin":$0..$2\n'
            '  db $AA, $BB ; patch\n'
            '  incbin "a.bin":4..$6\n'
            'assert pc() == D4Water26Low+6\n'
            'D4Water26LowCollision: incbin "a.bin"\n'
            '  dw $1234\n'
            'D4Water37Closed: incbin "b.bin"\n'
            'D4Water_Code:\n'
            '  LDA #$00\n'
        )
        out = self._emit(asm, {"a.bin": bytes(range(8)), "b.bin": b"\x07\x08"})
        self.assertEqual([(s.label, s.room, s.state) for s in out], [("D4Water26Low", 0x26, "Low"), ("D4Water37Closed", 0x37, "Closed")])
        self.assertEqual(out[0].data, bytes([0, 1, 0xAA, 0xBB, 4, 5]))
        self.assertEqual(out[1].data, b"\x07\x08")

    def test_missing_generated_file_is_reported_not_crashed(self) -> None:
        out = self._emit('D4Water25Low:  incbin "gen/25-low.bin"\n', {})
        self.assertIsNone(out[0].data)
        self.assertIn("gen/25-low.bin", out[0].unavailable or "")

    def test_unknown_state_and_data_directives_are_loud(self) -> None:
        with self.assertRaises(StreamError):
            self._emit('D4Water26Half: incbin "a.bin"\n', {"a.bin": b"\x00"})
        with self.assertRaises(StreamError):
            self._emit('D4Water26Low:\n  dw $1234\n', {})
        with self.assertRaises(StreamError):
            self._emit('D4Water26Low:\n  incbin "a.bin":$0..$9\n', {"a.bin": b"\x00\x01"})
        with self.assertRaises(StreamError):
            self._emit('D4Water26Low:\n  db SomeLabel+1\n', {})

    def test_bin_only_comparison_is_count_aware(self) -> None:
        a = RoomObj(0, 0x61, 1, 2, 3)
        b = RoomObj(1, 0xD9, 4, 5, 0)
        self.assertEqual(bin_only_objects([a, a, b], [a, b]), [a])
        self.assertEqual(bin_only_objects([a], [RoomObj(0, 0x61, 1, 2, 4)]), [a])  # size differs -> missing


class AllowlistFormatTests(unittest.TestCase):
    def test_allowlist_entries_are_well_formed_and_never_self_approved(self) -> None:
        entries = load_allowlist()
        self.assertTrue(entries, "allowlist is empty; delete the file's groups only if no object needs one")
        for group in sorted({e.group for e in entries}):
            rows = [e for e in entries if e.group == group]
            with self.subTest(group=group):
                head = rows[0]
                self.assertEqual(len({(e.room, e.state, e.needs_ruling, e.ruling, e.reason) for e in rows}), 1)
                self.assertIn(head.state, STREAM_STATES + ("*",))
                self.assertTrue(head.reason.strip(), "every group needs a reason")
                if not head.needs_ruling:
                    self.assertTrue(
                        (head.ruling or "").strip(),
                        "needs_ruling=false requires the ruling text (who, when, what) -- never self-approve",
                    )


class BinOnlyGeometryGate(unittest.TestCase):
    """In-play streams vs the saved Yaze room (the gate scawful asked for)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.streams = emitted_streams()
        cls.allow = load_allowlist()
        cls.z3ed = resolve_z3ed()
        cls.saved_ok = SAVED_ROM.is_file() and cls.z3ed is not None
        cls.skip_reason = None
        if not SAVED_ROM.is_file():
            cls.skip_reason = f"saved Yaze room ROM not found: {SAVED_ROM} (set OOS_SAVED_ROOM_ROM)"
        elif cls.z3ed is None:
            cls.skip_reason = "z3ed not found (set OOS_Z3ED_BIN)"
        cls.saved_by_room: dict[int, list[RoomObj]] = {}
        if cls.saved_ok:
            for room in sorted({s.room for s in cls.streams}):
                cls.saved_by_room[room] = saved_room_objects(cls.z3ed, SAVED_ROM, room)

    def _need_saved(self) -> None:
        if self.skip_reason:
            if REQUIRE_SAVED:
                self.fail(self.skip_reason)
            self.skipTest(self.skip_reason)

    def test_emitter_finds_the_d4_water_streams(self) -> None:
        labels = {s.label for s in self.streams}
        for expected in ("D4Water26Low", "D4Water26High", "D4Water37Closed"):
            self.assertIn(expected, labels)
        for s in self.streams:
            if s.data is not None:
                decoded = decode_object_stream(s.data)
                self.assertGreater(len(decoded.objects), 0, s.label)
                self.assertEqual(decoded.consumed, len(s.data), f"{s.label}: trailing bytes after the door list terminator")

    def test_decoder_matches_z3ed_on_the_saved_room(self) -> None:
        self._need_saved()
        rom = SAVED_ROM.read_bytes()
        for room, z3_objects in self.saved_by_room.items():
            with self.subTest(room=f"${room:02X}"):
                self.assertEqual(Counter(native_saved_room_objects(rom, room)), Counter(z3_objects))

    def test_no_bin_only_geometry_in_play(self) -> None:
        self._need_saved()
        findings, used, unavailable = find_bin_only(self.streams, self.saved_by_room, self.allow)
        if unavailable:
            sys.stderr.write(
                "room-bin gate: not evaluated (stream files absent): "
                + ", ".join(f"{s.label} [{s.unavailable}]" for s in unavailable)
                + "\n"
            )
        if findings:
            self.fail(format_findings(findings, SAVED_ROM))

    def test_allowlist_has_no_stale_entries(self) -> None:
        self._need_saved()
        evaluated = {(s.room, s.state) for s in self.streams if s.data is not None}
        _findings, used, _unavail = find_bin_only(self.streams, self.saved_by_room, self.allow)
        stale = [
            f"[{a.group}] ${a.room:02X} {a.state} {a.obj.label()}"
            for i, a in enumerate(self.allow)
            if used[i] == 0
            and any(r == a.room and (a.state == "*" or a.state == st) for r, st in evaluated)
        ]
        self.assertFalse(
            stale,
            "allowlisted objects that are no longer bin-only (drop them from "
            f"{ALLOWLIST_PATH.name}):\n  " + "\n  ".join(stale),
        )


if __name__ == "__main__":
    unittest.main()
