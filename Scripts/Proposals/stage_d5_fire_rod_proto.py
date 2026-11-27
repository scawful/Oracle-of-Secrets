#!/usr/bin/env python3
"""Stage Glacia Estate (D5) Fire-Rod Prototype onto an isolated ROM copy.

Allocates Room $012F header/sprites/pots and overflowing object streams
dynamically via Yaze `z3ed dungeon-stream-plan` (Bank $29 objects, Bank $09
sprites, Bank $5C pots) and Bank $22 free header scan, avoiding shared Bank $A7
and hardcoded offsets inside shared allocation regions.

Never modifies `master`, `.yazeproj/rom`, `Roms/`, or `DevBuilds/`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

BASELINE_EDITABLE_A_SHA256 = (
    "9a6e9c5ae0a50ff9bfa3203f41bb595fa90b7210135c1c61e6489433faa0b3c1"
)

HEADER_PTR_TABLE_PC = 0x110000     # Bank $22 ($22:8000 + rid*2, 320 rooms)
EXT_HEADER_PTR_PC = 0x117E00       # Bank $22 ($22:FE00 + (rid-$140)*2, v2)
OBJ_PTR_TABLE_PC = 0x0F8000        # Bank $1F ($1F:8000 + rid*3)
EXT_OBJ_PTR_PC = 0x117E20          # Bank $22 ($22:FE20 + (rid-$140)*3, v2)
SPRITE_PTR_OOSR_PC = 0x04EABC      # Bank $09 ($09:EABC + (rid-$128)*2)
SPRITE_PTR_OOSR2_PC = 0x04EC00     # Bank $09 ($09:EC00 + (rid-$140)*2)
SPRITE_PTR_BASE_PC = 0x04D2B2      # Bank $09 ($09:D2B2 + rid*2)
POT_PTR_TABLE_PC = 0x00DB69        # Bank $01 pot ptr table -> Bank $5C

TORCH_DATA_PC = 0x02736A           # $04:F36A
TORCH_LEN_PC = 0x0088C1            # $01:88C1
TORCH_MAX_BYTES = 288

BANK22_DATA_START_PC = 0x113650
BANK22_DATA_END_PC = 0x117E00
BANK09_OOSR1_TABLE_END_PC = 0x04EAEE  # $09:EABC..$09:EAEB + empty $EAEC..$EAED
BANK09_WIND_TRIBE_GUARD_PC = (0x04EC88, 0x04ECA0)
BANK29_START_PC = 0x148000
BANK29_END_PC = 0x150000
BANK5C_START_PC = 0x2E0000
BANK5C_END_PC = 0x2E7FFE

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_GEN = REPO_ROOT / "Scripts" / "Generate" / "generate_hack_manifest.py"
MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()


def snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0x7F
    off = addr & 0xFFFF
    if off < 0x8000:
        raise ValueError(f"Non-LoROM address 0x{addr:06X}")
    return bank * 0x8000 + (off - 0x8000)


def pc_to_snes(pc: int, *, fastrom: bool = True) -> int:
    bank = pc // 0x8000
    off = 0x8000 + (pc % 0x8000)
    if fastrom:
        bank |= 0x80
    return (bank << 16) | off


def assert_safe_output_path(target: Path) -> None:
    resolved = target.expanduser().resolve()
    parts_lower = [p.lower() for p in resolved.parts]
    if any(p.endswith(".yazeproj") for p in parts_lower):
        raise SystemExit(f"Refusing protected .yazeproj write: {resolved}")
    if "roms" in parts_lower or "devbuilds" in parts_lower:
        raise SystemExit(f"Refusing protected Roms/DevBuilds write: {resolved}")
    try:
        resolved.relative_to(MAIN_CHECKOUT)
    except ValueError:
        pass
    else:
        raise SystemExit(f"Refusing main checkout write: {resolved}")


def find_z3ed(explicit: Path | None = None) -> Path:
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(explicit)
    env_bin = os.environ.get("Z3ED_BIN")
    if env_bin:
        candidates.append(Path(env_bin))
    which_bin = shutil.which("z3ed")
    if which_bin:
        candidates.append(Path(which_bin))
    candidates.extend([
        Path.home() / ".local" / "bin" / "z3ed",
        Path("/usr/local/bin/z3ed"),
    ])
    for cand in candidates:
        if cand.is_file():
            return cand
    raise RuntimeError("z3ed binary not found; pass --z3ed or set Z3ED_BIN")


def _subtract_intervals(
    intervals: list[tuple[int, int]], excluded: list[tuple[int, int]]
) -> list[tuple[int, int]]:
    cur = sorted((a, b) for a, b in intervals if a < b)
    for ex_a, ex_b in excluded:
        if ex_a >= ex_b:
            continue
        nxt: list[tuple[int, int]] = []
        for a, b in cur:
            if ex_b <= a or ex_a >= b:
                nxt.append((a, b))
            else:
                if a < ex_a:
                    nxt.append((a, ex_a))
                if ex_b < b:
                    nxt.append((ex_b, b))
        cur = nxt
    return cur


def _contiguous_zero_runs(
    buf: bytes | bytearray, intervals: list[tuple[int, int]], min_len: int
) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    for start, end in intervals:
        run_start: int | None = None
        for pos in range(start, end):
            if buf[pos] == 0:
                if run_start is None:
                    run_start = pos
            else:
                if run_start is not None and pos - run_start >= min_len:
                    runs.append((run_start, pos))
                run_start = None
        if run_start is not None and end - run_start >= min_len:
            runs.append((run_start, end))
    return runs


def plan_dungeon_streams(
    raw: bytes, z3ed_bin: Path, root: Path = REPO_ROOT
) -> dict[str, dict[str, Any]]:
    """Run read-only `z3ed dungeon-stream-plan` over a disposable ROM copy."""
    with tempfile.TemporaryDirectory(prefix="oos-d5-plan-") as td:
        tdir = Path(td)
        tmp_rom = tdir / "plan_input.sfc"
        mf = tdir / "hack_manifest.json"
        tmp_rom.write_bytes(raw)
        subprocess.run(
            [
                sys.executable,
                str(MANIFEST_GEN),
                "--root", str(root),
                "--dev-rom", str(tmp_rom),
                "--rom", str(tmp_rom),
                "--hook-source", "python-scan",
                "--experimental-page-tile16",
                "-o", str(mf),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        plans: dict[str, dict[str, Any]] = {}
        for kind in ("objects", "sprites", "pot_items"):
            res = subprocess.run(
                [
                    str(z3ed_bin),
                    "dungeon-stream-plan",
                    f"--kind={kind}",
                    f"--manifest={mf}",
                    f"--rom={tmp_rom}",
                    "--format=json",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            plans[kind] = json.loads(res.stdout)
        return plans


def enc_obj(oid: int, x: int, y: int, sz: int = 0) -> bytes:
    assert 0 <= x < 64 and 0 <= y < 64
    if oid >= 0xF80:
        assert oid <= 0xFFF
        t = oid - 0xF80
        return bytes([
            ((x & 0x3F) << 2) | (t & 0x03),
            ((y & 0x3F) << 2) | ((t >> 2) & 0x03),
            0xF8 | ((t >> 4) & 0x07),
        ])
    if oid >= 0x100:
        assert oid <= 0x17F
        return bytes([
            0xFC | ((x >> 4) & 0x03),
            ((x & 0x0F) << 4) | ((y >> 2) & 0x0F),
            ((y & 0x03) << 6) | (oid - 0x100),
        ])
    assert 0 <= sz < 16
    return bytes([
        ((x & 0x3F) << 2) | ((sz >> 2) & 0x03),
        ((y & 0x3F) << 2) | (sz & 0x03),
        oid & 0xFF,
    ])


def dec_obj(rec: bytes) -> tuple[int, int, int]:
    b0, b1, b2 = rec
    if b2 >= 0xF8:
        oid = 0xF80 | ((b2 & 0x07) << 4) | ((b1 & 0x03) << 2) | (b0 & 0x03)
        return oid, b0 >> 2, b1 >> 2
    if b0 >= 0xFC:
        oid = 0x100 + (b2 & 0x3F)
        x = ((b0 & 0x03) << 4) | ((b1 >> 4) & 0x0F)
        y = ((b1 & 0x0F) << 2) | ((b2 >> 6) & 0x03)
        return oid, x, y
    return b2, b0 >> 2, b1 >> 2


def parse_room_stream(buf: bytearray, rid: int) -> dict[str, Any]:
    ptr_pc = OBJ_PTR_TABLE_PC + rid * 3 if rid < 0x140 else EXT_OBJ_PTR_PC + (rid - 0x140) * 3
    snes = int.from_bytes(buf[ptr_pc : ptr_pc + 3], "little")
    pc = snes_to_pc(snes)
    hdr2 = bytes(buf[pc : pc + 2])
    pos = pc + 2
    lists: list[list[bytes]] = [[], [], []]
    li = 0
    doors: list[bytes] = []
    has_f0ff = False
    while True:
        tok = bytes(buf[pos : pos + 2])
        if tok == b"\xff\xff":
            pos += 2
            li += 1
            if li == 3:
                break
            continue
        if tok == b"\xf0\xff":
            has_f0ff = True
            pos += 2
            while bytes(buf[pos : pos + 2]) != b"\xff\xff":
                doors.append(bytes(buf[pos : pos + 2]))
                pos += 2
            pos += 2
            break
        lists[li].append(bytes(buf[pos : pos + 3]))
        pos += 3
    return {
        "rid": rid,
        "snes": snes,
        "pc": pc,
        "orig_len": pos - pc,
        "hdr2": hdr2,
        "lists": lists,
        "doors": doors,
        "has_f0ff": has_f0ff,
    }


def serialize_room_stream(
    hdr2: bytes, lists: list[list[bytes]], doors: list[bytes], has_f0ff: bool = True
) -> bytes:
    out = bytearray(hdr2)
    for rec in lists[0]:
        out.extend(rec)
    out.extend(b"\xff\xff")
    for rec in lists[1]:
        out.extend(rec)
    out.extend(b"\xff\xff")
    for rec in lists[2]:
        out.extend(rec)
    if doors or has_f0ff:
        out.extend(b"\xf0\xff")
        for d in doors:
            out.extend(d)
    out.extend(b"\xff\xff")
    return bytes(out)


class Bank29StreamAllocator:
    """Copy-on-write room object allocator fed strictly by `z3ed dungeon-stream-plan`."""

    def __init__(self, buf: bytearray, objects_plan: dict[str, Any]) -> None:
        self.buf = buf
        raw_gaps = [
            (int(str(g["begin_pc"]), 0), int(str(g["end_pc"]), 0))
            for g in objects_plan.get("allocatable_intervals", [])
        ]
        # Exclude any expanded-room ($0128..$014F) Bank $29 streams already referenced by the ROM
        excluded: list[tuple[int, int]] = []
        for rid in range(0x128, 0x150):
            ptr_pc = OBJ_PTR_TABLE_PC + rid * 3 if rid < 0x140 else EXT_OBJ_PTR_PC + (rid - 0x140) * 3
            snes = int.from_bytes(buf[ptr_pc : ptr_pc + 3], "little")
            if (snes & 0xFFFF) >= 0x8000 and ((snes >> 16) & 0x7F) == 0x29:
                rm = parse_room_stream(buf, rid)
                excluded.append((rm["pc"], rm["pc"] + rm["orig_len"]))
        bank29_gaps = [
            (max(a, BANK29_START_PC), min(b, BANK29_END_PC))
            for a, b in raw_gaps
            if min(b, BANK29_END_PC) > max(a, BANK29_START_PC)
        ]
        # Prefer largest contiguous Bank $29 free intervals first.
        self.gaps: list[list[int]] = [
            [a, b]
            for a, b in sorted(
                _subtract_intervals(bank29_gaps, excluded),
                key=lambda iv: iv[1] - iv[0],
                reverse=True,
            )
        ]
        self.cow_bytes = 0

    def _alloc_bank29(self, size: int) -> int:
        for gap in self.gaps:
            if gap[1] - gap[0] >= size:
                addr = gap[0]
                gap[0] += size
                self.cow_bytes += size
                return addr
        raise RuntimeError(f"Insufficient Bank $29 dungeon-stream-plan free space for {size} B")

    def write_room(self, rid: int, payload: bytes, orig_pc: int | None, orig_len: int) -> dict[str, Any]:
        if orig_pc is not None and len(payload) <= orig_len:
            self.buf[orig_pc : orig_pc + len(payload)] = payload
            if len(payload) < orig_len:
                self.buf[orig_pc + len(payload) : orig_pc + orig_len] = b"\x00" * (orig_len - len(payload))
            mode = "in_place"
            snes = pc_to_snes(orig_pc)
        else:
            alloc_pc = self._alloc_bank29(len(payload))
            self.buf[alloc_pc : alloc_pc + len(payload)] = payload
            snes = pc_to_snes(alloc_pc, fastrom=True)
            ptr_pc = OBJ_PTR_TABLE_PC + rid * 3 if rid < 0x140 else EXT_OBJ_PTR_PC + (rid - 0x140) * 3
            self.buf[ptr_pc : ptr_pc + 3] = snes.to_bytes(3, "little")
            mode = "cow_bank29"
        return {"room": f"0x{rid:03X}", "mode": mode, "bytes": len(payload), "snes": f"0x{snes:06X}"}


def alloc_bank22_header(buf: bytearray) -> tuple[int, int]:
    occupied: list[tuple[int, int]] = [(0x110000, 0x110280), (0x117E00, 0x118000)]
    max_hdr_end = BANK22_DATA_START_PC
    for rid in range(0x150):
        ptr_off = HEADER_PTR_TABLE_PC + rid * 2 if rid < 0x140 else EXT_HEADER_PTR_PC + (rid - 0x140) * 2
        ptr16 = struct.unpack_from("<H", buf, ptr_off)[0]
        if ptr16 >= 0x8000:
            pc = snes_to_pc(0x220000 | ptr16)
            occupied.append((pc, pc + 14))
            if pc + 14 > max_hdr_end:
                max_hdr_end = pc + 14
    free = _subtract_intervals([(max_hdr_end, BANK22_DATA_END_PC)], occupied)
    zero_runs = _contiguous_zero_runs(buf, free, 14)
    if not zero_runs:
        free = _subtract_intervals([(BANK22_DATA_START_PC, BANK22_DATA_END_PC)], occupied)
        zero_runs = _contiguous_zero_runs(buf, free, 14)
    if not zero_runs:
        raise RuntimeError("No free 14-byte header slot in Bank $22")
    pc = zero_runs[0][0]
    return pc, pc_to_snes(pc, fastrom=False)


def _oosr_sprite_exclusions(buf: bytearray) -> list[tuple[int, int]]:
    excluded = [
        (SPRITE_PTR_OOSR_PC, BANK09_OOSR1_TABLE_END_PC),
        (SPRITE_PTR_OOSR2_PC, SPRITE_PTR_OOSR2_PC + 32),
    ]
    for rid in range(0x128, 0x150):
        ptr_off = SPRITE_PTR_OOSR_PC + (rid - 0x128) * 2 if rid < 0x140 else SPRITE_PTR_OOSR2_PC + (rid - 0x140) * 2
        ptr16 = struct.unpack_from("<H", buf, ptr_off)[0]
        if ptr16 >= 0x8000:
            pc = snes_to_pc(0x090000 | ptr16)
            pos = pc + 1
            while pos < 0x050000 and buf[pos] != 0xFF:
                pos += 3
            if pos < 0x050000:
                excluded.append((pc, pos + 1))
    return excluded


def alloc_bank09_sprites(buf: bytearray, needed: int, sprites_plan: dict[str, Any]) -> tuple[int, int]:
    raw_gaps = [
        (int(str(g["begin_pc"]), 0), int(str(g["end_pc"]), 0))
        for g in sprites_plan.get("allocatable_intervals", [])
    ]
    excluded = _oosr_sprite_exclusions(buf)
    free_no_wt = _subtract_intervals(raw_gaps, excluded + [BANK09_WIND_TRIBE_GUARD_PC])
    runs = _contiguous_zero_runs(buf, free_no_wt, needed)
    if not runs:
        free = _subtract_intervals(raw_gaps, excluded)
        runs = _contiguous_zero_runs(buf, free, needed)
    if not runs:
        raise RuntimeError(f"No free {needed}-byte zero run in Bank $09 sprite plan")
    # Prefer gaps outside OOSR relocatable / Wind Tribe tail if one exists, else first clean run.
    outside = [r for r in runs if r[1] <= SPRITE_PTR_OOSR_PC]
    pc = outside[0][0] if outside else runs[0][0]
    return pc, pc_to_snes(pc, fastrom=False)


def alloc_bank5c_pots(buf: bytearray, needed: int, pots_plan: dict[str, Any]) -> tuple[int, int]:
    raw_gaps = [
        (max(int(str(g["begin_pc"]), 0), BANK5C_START_PC), min(int(str(g["end_pc"]), 0), BANK5C_END_PC))
        for g in pots_plan.get("allocatable_intervals", [])
    ]
    raw_gaps = [(a, b) for a, b in raw_gaps if a < b]
    excluded: list[tuple[int, int]] = []
    for rid in range(0x128, 0x140):
        ptr16 = struct.unpack_from("<H", buf, POT_PTR_TABLE_PC + rid * 2)[0]
        if 0x8000 <= ptr16 < 0xFFFE:
            pc = snes_to_pc(0x5C0000 | ptr16)
            pos = pc
            while pos + 1 < BANK5C_END_PC and buf[pos : pos + 2] != b"\xff\xff":
                pos += 3
            excluded.append((pc, min(pos + 2, BANK5C_END_PC)))
    free = _subtract_intervals(raw_gaps, excluded)
    runs = _contiguous_zero_runs(buf, free, needed)
    if runs:
        pc = runs[0][0]
    else:
        fit = [g for g in free if g[1] - g[0] >= needed]
        if not fit:
            raise RuntimeError(f"No free {needed}-byte pot-item interval in Bank $5C plan")
        pc = fit[0][0]
    return pc, pc_to_snes(pc, fastrom=False)


def read_header(buf: bytearray, rid: int) -> tuple[int, bytearray]:
    ptr = struct.unpack_from("<H", buf, HEADER_PTR_TABLE_PC + rid * 2)[0]
    assert ptr >= 0x8000, f"Room 0x{rid:03X} has no header pointer"
    pc = snes_to_pc(0x220000 | ptr)
    return pc, bytearray(buf[pc : pc + 14])


def write_header(buf: bytearray, pc: int, hdr: bytearray) -> None:
    assert len(hdr) == 14
    buf[pc : pc + 14] = hdr


def apply_all(raw: bytes, *, z3ed_bin: Path | None = None) -> tuple[bytes, dict[str, Any]]:
    plans = plan_dungeon_streams(raw, z3ed_bin or find_z3ed())
    buf = bytearray(raw)
    alloc = Bank29StreamAllocator(buf, plans["objects"])
    room_reports: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    # 1. Room $00CC: Shifted Fire Rod Dais (+10,+3), Pulled East Gallery & Stair (50,40)
    # Preserve Codex bombable door West (2,15) 0x2E and [52] 0x0139 (9,6).
    # ------------------------------------------------------------------
    rm_cc = parse_room_stream(buf, 0x00CC)
    l0 = rm_cc["lists"][0]
    cc_remove = {7, 9, 10, 12, 16, 17, 18, 19, 29, 30, 31, 32, 34, 35, 36, 46, 71, 72, 73, 74}
    # Assert key indices match dump before pruning
    assert dec_obj(l0[39])[0] == 0x062 and dec_obj(l0[39])[1:] == (58, 28)
    assert dec_obj(l0[45]) == (0x00B6, 8, 6)
    assert dec_obj(l0[52])[0] == 0x139 and dec_obj(l0[52])[1:] == (9, 6)
    assert dec_obj(l0[74])[0] == 0xFB1 and dec_obj(l0[74])[1:] == (26, 32)
    new_l0 = []
    for i, rec in enumerate(l0):
        if i in cc_remove:
            continue
        if i == 39:
            new_l0.append(enc_obj(0x0062, 58, 28, 4))
        elif i == 45:
            new_l0.append(enc_obj(0x00B6, 9, 6, 2))
        else:
            new_l0.append(rec)
    new_l0.extend([
        # Shifted chest dais (+10, +3), with (43,37) clear of 0x00DC (33..42)
        enc_obj(0x00DC, 33, 36, 0),
        enc_obj(0x0FB1, 36, 35),
        enc_obj(0x0120, 34, 36),
        enc_obj(0x0120, 40, 36),
        enc_obj(0x0089, 31, 37, 0),
        enc_obj(0x0089, 43, 37, 0),
        # SE ceiling backing BEFORE corners/walls (sz=3 -> 58..61, zero OOB wrap)
        enc_obj(0x00C0, 58, 36, 3),
        enc_obj(0x00C0, 58, 46, 3),
        enc_obj(0x00A3, 49, 61, 6),
        enc_obj(0x0010, 48, 57, 4),
        # Pulled East gallery gate (46..49, 36..43), flush (50..57,36..39) + 0x0103 (58,36), spiral stair (50,40)
        enc_obj(0x0107, 46, 36),
        enc_obj(0x0002, 50, 36, 4),
        enc_obj(0x0103, 58, 36),
        enc_obj(0x0106, 46, 40),
        enc_obj(0x0001, 50, 40, 2),
        enc_obj(0x0139, 50, 41),
        enc_obj(0x0102, 54, 40),
        enc_obj(0x0062, 54, 44, 4),
        enc_obj(0x0080, 55, 45, 0),
        # Impassable firing barrier below open gate (45,44..52), 32x56 chasm, raised dais
        enc_obj(0x0069, 45, 44, 5),
        enc_obj(0x0022, 45, 52, 5),
        enc_obj(0x00A4, 46, 45, 0),
        enc_obj(0x00A4, 46, 48, 0),
        enc_obj(0x00C4, 50, 45, 0),
    ])
    cc_payload = serialize_room_stream(rm_cc["hdr2"], [new_l0, rm_cc["lists"][1], rm_cc["lists"][2]], rm_cc["doors"], rm_cc["has_f0ff"])
    room_reports.append(alloc.write_room(0x00CC, cc_payload, rm_cc["pc"], rm_cc["orig_len"]))
    hdr_pc, hdr = read_header(buf, 0x00CC)
    hdr[5] = 0x39  # tag1 = CustomTag
    write_header(buf, hdr_pc, hdr)

    # ------------------------------------------------------------------
    # 2. Room $00BB: Viewing bay, y=53 gate, latch (20,50), stair (5,45), W6 (34,15) 0x36
    # KEEP [28,29,30] 0x00BC pots intact! Clear W6 barrels & frame W6 on vertical 0x0061.
    # ------------------------------------------------------------------
    rm_bb = parse_room_stream(buf, 0x00BB)
    l0 = rm_bb["lists"][0]
    for pot_i in (28, 29, 30):
        assert dec_obj(l0[pot_i])[0] == 0x00BC
    assert dec_obj(l0[32])[0] == 0x0081 and dec_obj(l0[32])[1:] == (2, 41)
    bb_remove = {5, 6, 7, 8, 9, 10, 23, 24, 25, 26, 55, 56, 57, 60, 61, 62, 63, 64, 71, 85}
    new_l0 = [enc_obj(0x0081, 2, 49, 0) if i == 32 else rec for i, rec in enumerate(l0) if i not in bb_remove]
    new_l0.extend([
        # Framed NE alcove (clean square (34,4) corner, vertical 0x0061 (34,8) for W6 (34,15), barrels clear)
        enc_obj(0x0100, 34, 4),
        enc_obj(0x0001, 38, 4, 4),
        enc_obj(0x0061, 34, 8, 9),
        enc_obj(0x0121, 42, 23),
        enc_obj(0x0121, 44, 23),
        enc_obj(0x0121, 44, 20),
        # y=53 partition (18..27 meets 0x0082 flush), 0x011F latch, flush SW pier (x=5..12, y=41..48)
        enc_obj(0x0022, 5, 53, 5),
        enc_obj(0x0022, 18, 53, 6),
        enc_obj(0x011F, 20, 50),
        enc_obj(0x0002, 5, 41, 2),
        enc_obj(0x0105, 9, 41),
        enc_obj(0x0001, 5, 45, 2),
        enc_obj(0x0104, 9, 45),
        enc_obj(0x0139, 5, 46),
    ])
    bb_doors = list(rm_bb["doors"]) + [bytes.fromhex("6236")]  # West pos=6 (34,15) 0x36
    bb_payload = serialize_room_stream(rm_bb["hdr2"], [new_l0, rm_bb["lists"][1], rm_bb["lists"][2]], bb_doors, rm_bb["has_f0ff"])
    room_reports.append(alloc.write_room(0x00BB, bb_payload, rm_bb["pc"], rm_bb["orig_len"]))
    hdr_pc, hdr = read_header(buf, 0x00BB)
    assert hdr[5] == 0x04
    hdr[6] = 0x39  # tag2 = CustomTag
    write_header(buf, hdr_pc, hdr)

    # ------------------------------------------------------------------
    # 3. Room $012F: Dedicated B1 Cellar (SE <-> $00CC (50,40), NE dry hall,
    # NW-T4 pitless $D5 + 4-t8 trench + (14,8) brazier, SW (6,45) <-> $00BB)
    # ------------------------------------------------------------------
    assert struct.unpack_from("<H", buf, HEADER_PTR_TABLE_PC + 0x12F * 2)[0] == 0x0000
    assert int.from_bytes(buf[OBJ_PTR_TABLE_PC + 0x12F * 3 : OBJ_PTR_TABLE_PC + 0x12F * 3 + 3], "little") == 0x1F8780
    hdr12f_pc, hdr12f_snes = alloc_bank22_header(buf)
    struct.pack_into("<H", buf, HEADER_PTR_TABLE_PC + 0x12F * 2, hdr12f_snes & 0xFFFF)
    # bg2=0, col=0, pal=19 ($13), blk=11 ($0B), spr=41 ($29), fx=0, tag1=0x39, tag2=0, planes=0, hw=0, st=[$BB,$CC,0,0]
    buf[hdr12f_pc : hdr12f_pc + 14] = bytes([0x00, 0x13, 0x0B, 0x29, 0x00, 0x39, 0x00, 0x00, 0x00, 0x00, 0xBB, 0xCC, 0x00, 0x00])

    l0_12f = [
        # Inter-quadrant ceiling fill (zero self-overlap)
        enc_obj(0x00C0, 30, 4, 3),
        enc_obj(0x00C0, 30, 20, 2),
        enc_obj(0x00C0, 30, 36, 3),
        enc_obj(0x00C0, 30, 46, 3),
        enc_obj(0x00C0, 2, 30, 13),
        enc_obj(0x00C0, 18, 30, 13),
        enc_obj(0x00C0, 34, 30, 13),
        enc_obj(0x00C0, 50, 30, 9),

        # NW Chamber (NW-T4 pitless $D5 + 4-t8 spike/rail trench + (14,8) brazier)
        enc_obj(0x0100, 2, 4),
        enc_obj(0x0001, 6, 4, 10),
        enc_obj(0x0102, 26, 4),
        enc_obj(0x0061, 2, 8, 9),
        enc_obj(0x0062, 26, 8, 9),
        enc_obj(0x0101, 2, 26),
        enc_obj(0x0002, 6, 26, 10),
        enc_obj(0x0103, 26, 26),
        enc_obj(0x00DF, 6, 10, 12),
        enc_obj(0x00DF, 22, 10, 0),
        enc_obj(0x0022, 6, 10, 12),
        enc_obj(0x0022, 22, 10, 0),
        enc_obj(0x0022, 6, 13, 12),
        enc_obj(0x0022, 22, 13, 0),
        enc_obj(0x00D1, 8, 16, 13),
        enc_obj(0x0FD0, 18, 20),
        enc_obj(0x005E, 16, 16, 0),
        enc_obj(0x005E, 22, 18, 0),
        enc_obj(0x005E, 20, 24, 0),
        enc_obj(0x005E, 12, 24, 0),
        enc_obj(0x005E, 8, 20, 0),
        enc_obj(0x005E, 16, 22, 0),
        enc_obj(0x005E, 14, 18, 0),

        # NE Chamber (polished dry hallway between N8 (46,36) and W6 (34,15))
        enc_obj(0x0100, 34, 4),
        enc_obj(0x0001, 38, 4, 10),
        enc_obj(0x0102, 58, 4),
        enc_obj(0x0061, 34, 8, 9),
        enc_obj(0x0062, 58, 8, 9),
        enc_obj(0x0101, 34, 26),
        enc_obj(0x0002, 38, 26, 10),
        enc_obj(0x0103, 58, 26),
        enc_obj(0x00C4, 52, 12, 0),
        enc_obj(0x00C4, 40, 20, 0),
        enc_obj(0x0070, 46, 14, 2),
        enc_obj(0x0033, 38, 14, 2),
        enc_obj(0x0034, 38, 13, 8),
        enc_obj(0x0034, 38, 18, 3),
        enc_obj(0x0071, 45, 18, 4),
        enc_obj(0x0071, 50, 14, 8),
        enc_obj(0x0120, 42, 8),
        enc_obj(0x0120, 50, 8),
        enc_obj(0x00BC, 54, 8, 0),

        # SW Chamber (clean 8x8 pier at (5,45) matching $00BB without crystal pinch/void, straight trimmed runner)
        enc_obj(0x0100, 2, 36),
        enc_obj(0x0001, 6, 36, 10),
        enc_obj(0x0102, 26, 36),
        enc_obj(0x0061, 2, 40, 9),
        enc_obj(0x0062, 26, 40, 9),
        enc_obj(0x0101, 2, 58),
        enc_obj(0x0002, 6, 58, 10),
        enc_obj(0x0103, 26, 58),
        enc_obj(0x0070, 14, 40, 2),
        enc_obj(0x0071, 13, 40, 8),
        enc_obj(0x0071, 18, 40, 8),
        enc_obj(0x0034, 13, 52, 2),
        enc_obj(0x0002, 5, 41, 4),
        enc_obj(0x0001, 5, 45, 4),
        enc_obj(0x0138, 5, 46),       # slot 0 -> stairs[0] = $00BB (exact 5,46 match)

        # SE Chamber (stair (50,41) exact match w/ $00CC, N8 (45..50,36..39) & (46..49,40..43) clear)
        enc_obj(0x0100, 34, 36),
        enc_obj(0x0001, 38, 36, 10),
        enc_obj(0x0102, 58, 36),
        enc_obj(0x0061, 34, 40, 9),
        enc_obj(0x0062, 58, 40, 9),
        enc_obj(0x0101, 34, 58),
        enc_obj(0x0002, 38, 58, 10),
        enc_obj(0x0103, 58, 58),
        enc_obj(0x0FF9, 39, 36),
        enc_obj(0x00BC, 38, 53, 1),
        enc_obj(0x0001, 50, 40, 5),
        enc_obj(0x0138, 50, 41),      # slot 1 -> stairs[1] = $00CC (exact 50,41 match)
    ]
    doors_12f = [
        bytes.fromhex("8000"),  # N8 (46,36) 0x00: SE <-> NE
        bytes.fromhex("6200"),  # W6 (34,15) 0x00: NE <-> NW
        bytes.fromhex("6038"),  # N6 (14,36) 0x38: NW -> SW gated Top-Sided Shutter
    ]
    payload_12f = serialize_room_stream(bytes.fromhex("501c"), [l0_12f, [], []], doors_12f, True)
    room_reports.append(alloc.write_room(0x012F, payload_12f, None, 0))

    # $012F Sprites (dynamic z3ed dungeon-stream-plan --kind=sprites, Bank $09)
    # Sort=00; Freezor $A1 @ (sx=20, sy=18) -> byte (18, 20, A1) matching 0xFF9 (39,36); IceBlock $D5 @ (sx=5, sy=9)
    spr12f_data = bytes([0x00, 18, 20, 0xA1, 9, 5, 0xD5, 0xFF])
    spr12f_pc, spr12f_snes = alloc_bank09_sprites(buf, len(spr12f_data), plans["sprites"])
    buf[spr12f_pc : spr12f_pc + len(spr12f_data)] = spr12f_data
    struct.pack_into("<H", buf, SPRITE_PTR_OOSR_PC + (0x12F - 0x128) * 2, spr12f_snes & 0xFFFF)

    # $012F Pot Items (dynamic z3ed dungeon-stream-plan --kind=pot_items, Bank $5C): (38,53)=0x0C, (40,53)=0x0C
    w_pot1 = (53 * 64 + 38) * 2  # 0x1ACC
    w_pot2 = (53 * 64 + 40) * 2  # 0x1AD0
    pot12f_data = struct.pack("<HBHBH", w_pot1, 0x0C, w_pot2, 0x0C, 0xFFFF)
    pot12f_pc, pot12f_snes = alloc_bank5c_pots(buf, len(pot12f_data), plans["pot_items"])
    buf[pot12f_pc : pot12f_pc + len(pot12f_data)] = pot12f_data
    struct.pack_into("<H", buf, POT_PTR_TABLE_PC + 0x12F * 2, pot12f_snes & 0xFFFF)

    # ------------------------------------------------------------------
    # 4. Room $00AE: SE dry stair bay (52,36) -> $0DC, SW door 6100 (14,58) -> $0BE
    # ------------------------------------------------------------------
    rm_ae = parse_room_stream(buf, 0x00AE)
    l0 = rm_ae["lists"][0]
    assert dec_obj(l0[25])[0] == 0x138 and dec_obj(l0[25])[1:] == (8, 4)
    assert dec_obj(l0[43])[0] == 0x069 and dec_obj(l0[43])[1:] == (48, 39)
    ae_remove = {6, 7, 8, 9, 10, 16, 18, 56, 57}
    new_l0 = []
    for i, rec in enumerate(l0):
        if i in ae_remove:
            continue
        if i == 0:
            new_l0.append(enc_obj(0x0002, 14, 58, 6))
        elif i == 19:
            new_l0.append(enc_obj(0x00C0, 52, 54, 9))
        elif i == 31:
            new_l0.append(enc_obj(0x0101, 10, 58))
        elif i == 32:
            new_l0.append(enc_obj(0x0061, 10, 40, 9))
        elif i == 41:
            new_l0.append(enc_obj(0x0022, 37, 39, 7))
        elif i == 42:
            new_l0.append(enc_obj(0x0022, 37, 58, 7))
        elif i == 43:
            new_l0.append(enc_obj(0x0069, 47, 39, 5))
        elif i == 44:
            new_l0.append(enc_obj(0x0069, 47, 50, 5))
        elif i == 55:
            new_l0.append(enc_obj(0x0103, 26, 58))
        else:
            # Back SW north wall (18..25, 36..39) BEFORE [50] 0xFDC bookcase so all 24 cells render
            if dec_obj(rec)[:3] == (0x0FDC, 20, 36):
                new_l0.append(enc_obj(0x0001, 18, 36, 4))
            new_l0.append(rec)
        # Insert SE wall spine before [43] 0x0069
        if i == 15:
            new_l0.extend([
                enc_obj(0x0100, 48, 36),
                enc_obj(0x0061, 48, 40, 2),
                enc_obj(0x0104, 48, 44),
            ])
    new_l0.extend([
        # Close NE/East wall (26, 36..57) + SE stair bay
        enc_obj(0x0102, 26, 36),
        enc_obj(0x0062, 26, 40, 9),
        enc_obj(0x0001, 52, 36, 3),
        enc_obj(0x0102, 58, 36),
        enc_obj(0x0062, 58, 40, 4),
        enc_obj(0x0138, 52, 36),  # slot 1 -> $00DC
    ])
    ae_doors = list(rm_ae["doors"]) + [bytes.fromhex("6100")]  # South pos=6 (14,58) 0x00 <-> $00BE NW
    ae_payload = serialize_room_stream(rm_ae["hdr2"], [new_l0, rm_ae["lists"][1], rm_ae["lists"][2]], ae_doors, rm_ae["has_f0ff"])
    room_reports.append(alloc.write_room(0x00AE, ae_payload, rm_ae["pc"], rm_ae["orig_len"]))
    hdr_pc, hdr = read_header(buf, 0x00AE)
    hdr[8] &= ~0x30  # TGTLAYERS2 = 0
    hdr[11] = 0xDC   # stairs[1] = $00DC
    write_header(buf, hdr_pc, hdr)

    # ------------------------------------------------------------------
    # 5. Room $00BE: Anti-bypass (remove W8 (34,47)), clean SE wall (no y=49..52 hole), NW (14,4)
    # ------------------------------------------------------------------
    rm_be = parse_room_stream(buf, 0x00BE)
    l0 = rm_be["lists"][0]
    be_remove = {11, 12, 13, 15, 26, 52}
    new_l0 = []
    for i, rec in enumerate(l0):
        if i in be_remove:
            continue
        if i == 4:
            new_l0.append(enc_obj(0x0064, 23, 19, 10))
        elif i == 10:
            new_l0.append(enc_obj(0x0003, 9, 15, 6))
        elif i == 14:
            new_l0.append(enc_obj(0x010A, 23, 15))
        elif i == 31:
            new_l0.append(enc_obj(0x0061, 34, 45, 2))
        elif i == 35:
            new_l0.append(enc_obj(0x0061, 34, 49, 3))
        else:
            new_l0.append(rec)
    be_doors = [d for d in rm_be["doors"] if d != bytes.fromhex("8200")]
    assert len(be_doors) == 2
    be_doors.append(bytes.fromhex("0000"))  # North pos=0 (14,4) 0x00 <-> $0AE SW
    be_payload = serialize_room_stream(rm_be["hdr2"], [new_l0, rm_be["lists"][1], rm_be["lists"][2]], be_doors, rm_be["has_f0ff"])
    room_reports.append(alloc.write_room(0x00BE, be_payload, rm_be["pc"], rm_be["orig_len"]))

    # ------------------------------------------------------------------
    # 6. Room $00DC: Return stair (52,36) 0x139, finished Estate walls,
    #    revised Estate furniture (carpets, bookcases, barrels),
    #    puzzle anti-bypass blocks at (28,43) & (38,43), and Cave wall ice
    #    flair cleanup (preserving only the two 0x00B6 spiral-stair sills).
    # ------------------------------------------------------------------
    rm_dc = parse_room_stream(buf, 0x00DC)
    l0 = rm_dc["lists"][0]
    assert dec_obj(l0[48])[0] == 0xF99 and dec_obj(l0[48])[1:] == (54, 40)
    assert dec_obj(l0[92])[0] == 0x138 and dec_obj(l0[92])[1:] == (9, 6)
    for flair_idx, flair_id, flair_xy in (
        (4, 0x091, (58, 13)),
        (73, 0x091, (40, 53)),
        (78, 0x0B6, (6, 41)),
        (79, 0x0B6, (16, 41)),
        (80, 0x0B7, (6, 58)),
        (82, 0x090, (2, 45)),
        (91, 0x090, (2, 20)),
        (96, 0x090, (2, 12)),
        (97, 0x091, (16, 15)),
    ):
        assert dec_obj(l0[flair_idx]) == (flair_id, *flair_xy)
    dc_remove = {
        1, 4, 6, 10, 11, 13, 14, 15, 18, 19, 25, 26, 29, 30, 33, 36,
        40, 41, 46, 47, 49, 50, 54, 55, 57, 58, 59, 62, 63, 65,
        66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80,
        81, 82, 84, 85, 88, 91, 96, 97, 111, 112,
    }
    new_l0 = []
    for i, rec in enumerate(l0):
        if i in dc_remove:
            continue
        if i == 8:
            # East leg of right south pier (40,53..58) matching y=58 south wall
            new_l0.append(enc_obj(0x0062, 40, 53, 3))
        elif i == 20:
            # West-peninsula inner wall behind corners [021] (20,28) and [020] (20,41)
            new_l0.append(enc_obj(0x0061, 20, 32, 5))
            new_l0.append(rec)
        elif i == 48:
            # Relocated Small Key chest beside divider spur; keep carpet under chest area cleanly
            new_l0.append(enc_obj(0x0033, 50, 45, 1))
            new_l0.append(enc_obj(0x0034, 50, 44, 4))
            new_l0.append(enc_obj(0x0034, 52, 49, 2))
            new_l0.append(enc_obj(0x0071, 49, 45, 0))
            new_l0.append(enc_obj(0x0F99, 48, 41))
        elif i == 56:
            # Align right south pier outer SE corner & close south edge across y=60..61
            new_l0.append(enc_obj(0x0061, 48, 53, 3))
            new_l0.append(enc_obj(0x0101, 48, 58))
            new_l0.append(enc_obj(0x00C0, 44, 53, 1))
            new_l0.append(enc_obj(0x0000, 44, 60, 2))
        elif i == 92:
            # NW stair landing carpet + center gallery library alcoves + anti-bypass row at y=43
            new_l0.append(enc_obj(0x0070, 9, 10, 3))
            new_l0.append(enc_obj(0x0071, 8, 10, 12))
            new_l0.append(enc_obj(0x0071, 13, 10, 12))
            new_l0.append(enc_obj(0x0FDC, 24, 22))
            new_l0.append(enc_obj(0x0FDC, 34, 22))
            new_l0.append(enc_obj(0x0129, 30, 22))
            new_l0.append(enc_obj(0x005E, 24, 43, 0))
            new_l0.append(enc_obj(0x005E, 28, 43, 0))
            new_l0.append(enc_obj(0x005E, 34, 43, 0))
            new_l0.append(enc_obj(0x005E, 38, 43, 0))
            new_l0.append(enc_obj(0x00BC, 6, 56, 0))
            new_l0.append(enc_obj(0x0FDE, 8, 56))
            new_l0.append(enc_obj(0x00BC, 10, 56, 0))
        else:
            new_l0.append(rec)
        # Keep return bay & Option B2 throat (y=32..35 continuous wall, y=36..39 open floor + sealed 0x139, y=40..43 finished spur)
        if i == 32:
            new_l0.extend([
                enc_obj(0x0106, 40, 32),
                enc_obj(0x0001, 44, 32, 7),
                enc_obj(0x0102, 58, 32),
                enc_obj(0x00C4, 44, 36, 4),
                enc_obj(0x0001, 52, 36, 4),
                enc_obj(0x0062, 58, 36, 11),
                enc_obj(0x005E, 40, 40, 0),
                enc_obj(0x005E, 40, 42, 0),
                enc_obj(0x0FDC, 42, 40),
            ])
        elif i == 64:
            # Close left south pier cleanly flush with y=58..61 continuous south wall
            new_l0.extend([
                enc_obj(0x0062, 12, 53, 3),
                enc_obj(0x0061, 20, 53, 3),
                enc_obj(0x0103, 12, 58),
                enc_obj(0x0101, 20, 58),
                enc_obj(0x0103, 40, 58),
                enc_obj(0x0002, 24, 58, 8),
                enc_obj(0x00C0, 16, 53, 1),
                enc_obj(0x0000, 16, 60, 2),
            ])
    new_l0.extend([
        enc_obj(0x00B6, 9, 6, 2),
        enc_obj(0x0102, 16, 6),
        enc_obj(0x0138, 9, 6),   # re-draw NW stair above carpet/pilaster
        enc_obj(0x00B6, 52, 36, 2), # clear y=39 stair sill under 0x139 for Estate $82
        enc_obj(0x0139, 52, 36), # slot 1 -> $00AE
    ])
    dc_payload = serialize_room_stream(rm_dc["hdr2"], [new_l0, rm_dc["lists"][1], rm_dc["lists"][2]], rm_dc["doors"], rm_dc["has_f0ff"])
    room_reports.append(alloc.write_room(0x00DC, dc_payload, rm_dc["pc"], rm_dc["orig_len"]))
    hdr_pc, hdr = read_header(buf, 0x00DC)
    hdr[8] &= ~0x30  # TGTLAYERS2 = 0
    hdr[11] = 0xAE   # stairs[1] = $00AE
    write_header(buf, hdr_pc, hdr)

    # ------------------------------------------------------------------
    # 7. Room $00DD: DD-F3 Pitless Fire-Rod-Reset Redesign
    # ------------------------------------------------------------------
    rm_dd = parse_room_stream(buf, 0x00DD)
    l0 = rm_dd["lists"][0]
    dd_remove = {61, 63, 64, 65, 66, 67}
    for chk, oid in ((63, 0xF93), (64, 0xA4), (67, 0xA4)):
        assert dec_obj(l0[chk])[0] == oid
    assert dec_obj(l0[57]) == (0x0022, 46, 45)
    new_l0 = []
    for i, rec in enumerate(l0):
        if i in dd_remove:
            continue
        if i == 57:
            new_l0.append(enc_obj(0x0022, 41, 45, 14))  # border (41..58, 45) flush with 0x069 (41,45)
        else:
            new_l0.append(rec)
    new_l0.extend([
        enc_obj(0x0FD0, 50, 52),
        enc_obj(0x005E, 48, 46, 0),
        enc_obj(0x005E, 52, 48, 0),
        enc_obj(0x005E, 48, 52, 0),
        enc_obj(0x005E, 54, 54, 0),
        enc_obj(0x005E, 42, 56, 0),
        enc_obj(0x005E, 50, 56, 0),
    ])
    dd_payload = serialize_room_stream(rm_dd["hdr2"], [new_l0, rm_dd["lists"][1], rm_dd["lists"][2]], rm_dd["doors"], rm_dd["has_f0ff"])
    room_reports.append(alloc.write_room(0x00DD, dd_payload, rm_dd["pc"], rm_dd["orig_len"]))

    # ------------------------------------------------------------------
    # 8. Hygiene rooms: $09E, $0CD, $0AF, $0BF, $09F
    # ------------------------------------------------------------------
    # $09E: Freezor $A1 (23,10) -> (23,2) + 0x0FF9 (45,4)
    rm_9e = parse_room_stream(buf, 0x009E)
    new_l0_9e = list(rm_9e["lists"][0]) + [enc_obj(0x0FF9, 45, 4)]
    p9e = serialize_room_stream(rm_9e["hdr2"], [new_l0_9e, rm_9e["lists"][1], rm_9e["lists"][2]], rm_9e["doors"], rm_9e["has_f0ff"])
    room_reports.append(alloc.write_room(0x009E, p9e, rm_9e["pc"], rm_9e["orig_len"]))
    spr9e_ptr = struct.unpack_from("<H", buf, SPRITE_PTR_BASE_PC + 0x09E * 2)[0]
    spr9e_pc = snes_to_pc(0x090000 | spr9e_ptr)
    # 9th sprite (sort byte + 8*3 = +25): 0a 17 a1 -> 02 17 a1
    assert bytes(buf[spr9e_pc + 25 : spr9e_pc + 28]) == b"\x0a\x17\xa1"
    buf[spr9e_pc + 25] = 0x02

    # $0CD: Remove orphan [45] 0x0FF9 (27,4) and duplicate door b3 40
    rm_cd = parse_room_stream(buf, 0x00CD)
    assert dec_obj(rm_cd["lists"][0][45])[0] == 0xFF9
    new_l0_cd = [rec for i, rec in enumerate(rm_cd["lists"][0]) if i != 45]
    cd_doors = [d for i, d in enumerate(rm_cd["doors"]) if not (i == 2 and d == bytes.fromhex("b340"))]
    assert len(cd_doors) == len(rm_cd["doors"]) - 1
    pcd = serialize_room_stream(rm_cd["hdr2"], [new_l0_cd, rm_cd["lists"][1], rm_cd["lists"][2]], cd_doors, rm_cd["has_f0ff"])
    room_reports.append(alloc.write_room(0x00CD, pcd, rm_cd["pc"], rm_cd["orig_len"]))

    # $0AF: Clamp 0x00C0 (16,55) sz=15 -> 13 (idx 66 on editable_A, 67 on live .yazeproj/rom)
    rm_af = parse_room_stream(buf, 0x00AF)
    af_c0_idxs = [i for i, rec in enumerate(rm_af["lists"][0]) if dec_obj(rec) == (0x00C0, 16, 55)]
    assert len(af_c0_idxs) == 1, f"Expected one 0x00C0 (16,55) in $00AF, got {af_c0_idxs}"
    new_l0_af = list(rm_af["lists"][0])
    new_l0_af[af_c0_idxs[0]] = enc_obj(0x00C0, 16, 55, 13)
    paf = serialize_room_stream(rm_af["hdr2"], [new_l0_af, rm_af["lists"][1], rm_af["lists"][2]], rm_af["doors"], rm_af["has_f0ff"])
    room_reports.append(alloc.write_room(0x00AF, paf, rm_af["pc"], rm_af["orig_len"]))

    # $0BF: Shift [55] 0x00A4 (30,30) -> (30,28); door 81 38 -> 81 00; tag1 0x16 -> 0x00
    rm_bf = parse_room_stream(buf, 0x00BF)
    assert dec_obj(rm_bf["lists"][0][55]) == (0x00A4, 30, 30)
    new_l0_bf = list(rm_bf["lists"][0])
    new_l0_bf[55] = enc_obj(0x00A4, 30, 28, 0)
    bf_doors = [bytes.fromhex("8100") if d == bytes.fromhex("8138") else d for d in rm_bf["doors"]]
    pbf = serialize_room_stream(rm_bf["hdr2"], [new_l0_bf, rm_bf["lists"][1], rm_bf["lists"][2]], bf_doors, rm_bf["has_f0ff"])
    room_reports.append(alloc.write_room(0x00BF, pbf, rm_bf["pc"], rm_bf["orig_len"]))
    hdr_pc, hdr = read_header(buf, 0x00BF)
    assert hdr[5] == 0x16
    hdr[5] = 0x00
    write_header(buf, hdr_pc, hdr)

    # $09F: Shift [37] (57,4)->(56,4) & [38] (57,14)->(56,14) 0x00C0; tag1 0x17 -> 0x00
    rm_9f = parse_room_stream(buf, 0x009F)
    assert dec_obj(rm_9f["lists"][0][37]) == (0x00C0, 57, 4)
    assert dec_obj(rm_9f["lists"][0][38]) == (0x00C0, 57, 14)
    new_l0_9f = list(rm_9f["lists"][0])
    new_l0_9f[37] = enc_obj(0x00C0, 56, 4, 7)
    new_l0_9f[38] = enc_obj(0x00C0, 56, 14, 7)
    p9f = serialize_room_stream(rm_9f["hdr2"], [new_l0_9f, rm_9f["lists"][1], rm_9f["lists"][2]], rm_9f["doors"], rm_9f["has_f0ff"])
    room_reports.append(alloc.write_room(0x009F, p9f, rm_9f["pc"], rm_9f["orig_len"]))
    hdr_pc, hdr = read_header(buf, 0x009F)
    assert hdr[5] == 0x17
    hdr[5] = 0x00
    write_header(buf, hdr_pc, hdr)

    # ------------------------------------------------------------------
    # 9. kTorchData ($04:F36A): append $00CC (51,46) & $012F (14,8) unlit
    # ------------------------------------------------------------------
    cur_torch_len = struct.unpack_from("<H", buf, TORCH_LEN_PC)[0]
    assert cur_torch_len == 82
    extra = struct.pack(
        "<HHHHHH",
        0x00CC, (46 * 64 + 51) * 2, 0xFFFF,
        0x012F, (8 * 64 + 14) * 2, 0xFFFF,
    )
    new_torch_len = cur_torch_len + len(extra)
    assert new_torch_len <= TORCH_MAX_BYTES
    buf[TORCH_DATA_PC + cur_torch_len : TORCH_DATA_PC + new_torch_len] = extra
    struct.pack_into("<H", buf, TORCH_LEN_PC, new_torch_len)

    return bytes(buf), {
        "rooms": room_reports,
        "allocations": {
            "header_snes": f"0x{hdr12f_snes:06X}",
            "sprites_snes": f"0x{spr12f_snes:06X}",
            "pots_snes": f"0x{pot12f_snes:06X}",
            "cow_bank": "0x29",
            "cow_used_bytes": alloc.cow_bytes,
        },
        "kTorchData_len_before": cur_torch_len,
        "kTorchData_len_after": new_torch_len,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="Input ROM copy")
    parser.add_argument("--output", type=Path, default=None, help="Safe output staged ROM path")
    parser.add_argument("--apply", action="store_true", help="Write staged output ROM")
    parser.add_argument("--z3ed", type=Path, default=None, help="Path to z3ed binary for dungeon-stream-plan")
    parser.add_argument(
        "--require-baseline-sha256",
        action="store_true",
        help="Reject input ROMs whose SHA-256 differs from the historical editable_A snapshot.",
    )
    args = parser.parse_args(argv)

    raw = args.rom.read_bytes()
    src_sha = hashlib.sha256(raw).hexdigest()
    if args.require_baseline_sha256 and src_sha != BASELINE_EDITABLE_A_SHA256:
        raise SystemExit(
            f"Unexpected input ROM SHA-256 {src_sha} (expected {BASELINE_EDITABLE_A_SHA256})"
        )

    z3ed_bin = find_z3ed(args.z3ed)
    staged, report = apply_all(raw, z3ed_bin=z3ed_bin)
    dst_sha = hashlib.sha256(staged).hexdigest()

    if args.apply:
        if args.output is None:
            raise SystemExit("--apply requires --output")
        assert_safe_output_path(args.output)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(staged)

    print(json.dumps({
        "source": str(args.rom),
        "source_sha256": src_sha,
        "output": str(args.output) if args.apply else None,
        "output_sha256": dst_sha,
        "applied": bool(args.apply),
        **report,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
