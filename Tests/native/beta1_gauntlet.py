#!/usr/bin/env python3
"""Option 1 Pre-Ship Gauntlet harness for Oracle of Secrets Beta 1 (v0.9.0-b68).

Runs deterministic native checks in headless Mesen2 (and optional static/BPS checks)
reusing suite_runner infrastructure without touching live project ROMs or shared locks.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import suite_runner as suite  # noqa: E402
from suite_runner import (  # noqa: E402
    AREA,
    BRIGHT,
    CHOICE,
    GAME_STATE,
    INDOORS,
    LINK_GFX,
    LINK_STATE,
    LINK_X,
    LINK_Y,
    MASK,
    MODULE,
    MSG_SUB,
    PLAYABLE,
    ROOM,
    SAVED_WORLD,
    SRAM_BASE,
    SUB,
    MesenRuntime,
    build_report,
    classify,
    discover_symbols,
    exit_code,
    format_text,
    make_finding,
    parse_int,
    seal_checksum,
    sha256_file,
    slot_report,
)

SUITE_NAME = "beta1-option1-gauntlet"

# Additional WRAM / SRAM / VRAM addresses beyond suite_runner exports.
BG1H = 0x7E00E0
BG2H = 0x7E00E2
BG1V = 0x7E00E6
BG2V = 0x7E00E8

SFX_BGM = 0x7E012C
SFX1 = 0x7E012D
SFX2 = 0x7E012E
SFX3 = 0x7E012F

MENU_MODE = 0x7E0200
ITEM_CURSOR = 0x7E0202
SONG_FLAG = 0x7E0300
CURRENT_SONG = 0x7E030F
LINK_DIR = 0x7E002F  # 0=Up, 2=Down, 4=Left, 6=Right (vanilla Link facing)
OAM_BUF = 0x7E0800
OAM_BYTES = 544
TILEMAPA = 0x7E2000
TILEMAP_BYTES = 0x2000

SOARING_ORIGIN_WORLD = 0x7EC13C
SOARING_VIEW_WORLD = 0x7EC13D
FLUTE_CURSOR = 0x7E1AF0

KORL_MOUNTED = 0x7FF3D4
KORL_HAS_ANCHOR = 0x7FF3D5
KORL_ANCHOR_X = 0x7FF3D6
KORL_ANCHOR_Y = 0x7FF3D8
KORL_ANCHOR_AREA = 0x7FF3DA
KORL_ANCHOR_DIR = 0x7FF3DB

HAMMER = 0x7EF34B
FLUTE = 0x7EF34C
FLIPPERS = 0x7EF356
SWORD_LEVEL = 0x7EF359
TRAVEL_SPOTS = 0x7EF412
SIDE_QUEST2 = 0x7EF3D7
SKY_SOARING_LEARNED = 0x7EF3B2
SWORD_STORY_BLADE = 0x7EF3BC
SWORD_SLOT_FLAGS = 0x7EF3BD
SPECIAL_TRAVEL_SPOTS = 0x7EF438
KORL_UNLOCKED = 0x7EF439

SKY_SOARING_TOKEN = 0xA5
SIDEQUEST2_EPONA_SONG = 0x20
SWORD_FLAG_HEAVY_OWNED = 0x01
SWORD_FLAG_HEAVY_EQUIPPED = 0x02
SWORD_FLAG_HEAVY_REFORGED = 0x04

BUSH_TILE16 = 0x0036
BUSH_REVEALED_TILE16 = 0x0DC7
BANK1B_SELECT_BUSH_JSL_PC = 0x0DBEAF
WAYWARD_BANK34_FLOOR_PC = 0x34BC00
VRAM_SHADOW_6C_BYTE = 0x8F80  # VRAM word $47C0 (CHR $7C/$7D)
VRAM_SHADOW_6C_LEN = 64

B58_DEFAULT_REL = Path("Roms/device-saves/backup-handheld-20261117T064329Z-5u_m450h/Oracle - Main b58.srm")
B58_EXPECTED_SHA256 = "62f6f0a3e19018c1f29c8ac41990cd6f678025237d4767ce17f615e102375aaf"


@dataclass(frozen=True)
class ReopenTarget:
    key: str
    label: str
    entrance: int
    room: int
    parent_map: int
    expected_areas: tuple[int, ...] = ()
    waived: bool = False


COLD_REOPEN_TARGETS: tuple[ReopenTarget, ...] = (
    ReopenTarget("d1_mushroom_grotto", "D1 Mushroom Grotto", 0x26, 0x004A, 0x10, (0x10,)),
    ReopenTarget("d5_glacia_estate", "D5 Glacia Estate", 0x34, 0x00DB, 0x06, (0x06,)),
    ReopenTarget("d6_goron_mines", "D6 Goron Mines", 0x27, 0x0098, 0x36, (0x36,)),
    ReopenTarget("d8_sky_tower", "D8 Sky Tower", 0x29, 0x0090, 0x87, (0x87,)),
    ReopenTarget("hall_of_secrets", "Hall of Secrets", 0x02, 0x0012, 0x80, (0x80, 0x0E)),
    ReopenTarget("abyss_windmill", "Abyss Windmill (Shrine of Wisdom)", 0x33, 0x00C9, 0x63, (0x63,)),
)

D3_WAIVED_TARGETS: tuple[ReopenTarget, ...] = (
    ReopenTarget("d3_main_0059", "D3 Kalyxo Castle Main ($0059)", 0x2B, 0x0059, 0x0B, (0x0B,), waived=True),
    ReopenTarget("d3_prison_0055", "D3 Kalyxo Castle Prison ($0055)", 0x32, 0x0055, 0x0B, (0x0B,), waived=True),
)


def snes_lorom_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0xFF
    offset = addr & 0xFFFF
    return ((bank & 0x7F) * 0x8000) + (offset - 0x8000)


def _decode_bps_vlv(blob: bytes, pos: int) -> tuple[int, int]:
    data = 0
    shift = 1
    while True:
        if pos >= len(blob):
            raise ValueError("Unexpected EOF in BPS VLV stream")
        x = blob[pos]
        pos += 1
        data += (x & 0x7F) * shift
        if x & 0x80:
            return data, pos
        shift <<= 7
        data += shift


def apply_bps_patch(vanilla_bytes: bytes, patch_bytes: bytes) -> bytes:
    """Apply a Beat BPS1 patch cleanly in Python and verify all three CRC32 footers."""
    if len(patch_bytes) < 16 or patch_bytes[:4] != b"BPS1":
        raise ValueError("Not a valid BPS1 patch")
    patch_crc_stored = int.from_bytes(patch_bytes[-4:], "little")
    patch_crc_actual = zlib.crc32(patch_bytes[:-4]) & 0xFFFFFFFF
    if patch_crc_stored != patch_crc_actual:
        raise ValueError(f"BPS patch CRC32 mismatch: {patch_crc_actual:08x} != {patch_crc_stored:08x}")
    target_crc_stored = int.from_bytes(patch_bytes[-8:-4], "little")
    source_crc_stored = int.from_bytes(patch_bytes[-12:-8], "little")
    if (zlib.crc32(vanilla_bytes) & 0xFFFFFFFF) != source_crc_stored:
        raise ValueError("Vanilla ROM CRC32 does not match BPS source CRC32")

    pos = 4
    source_size, pos = _decode_bps_vlv(patch_bytes, pos)
    target_size, pos = _decode_bps_vlv(patch_bytes, pos)
    meta_size, pos = _decode_bps_vlv(patch_bytes, pos)
    if source_size != len(vanilla_bytes):
        raise ValueError(f"Vanilla ROM length {len(vanilla_bytes)} != BPS expected {source_size}")
    pos += meta_size
    end = len(patch_bytes) - 12
    output = bytearray()
    src_rel = 0
    dst_rel = 0

    while pos < end:
        action, pos = _decode_bps_vlv(patch_bytes, pos)
        mode = action & 3
        length = (action >> 2) + 1
        if mode == 0:  # SourceRead
            out_off = len(output)
            output.extend(vanilla_bytes[out_off:out_off + length])
        elif mode == 1:  # TargetRead
            output.extend(patch_bytes[pos:pos + length])
            pos += length
        elif mode == 2:  # SourceCopy
            rel, pos = _decode_bps_vlv(patch_bytes, pos)
            src_rel += (-1 if (rel & 1) else 1) * (rel >> 1)
            output.extend(vanilla_bytes[src_rel:src_rel + length])
            src_rel += length
        else:  # TargetCopy
            rel, pos = _decode_bps_vlv(patch_bytes, pos)
            dst_rel += (-1 if (rel & 1) else 1) * (rel >> 1)
            for _ in range(length):
                output.append(output[dst_rel])
                dst_rel += 1

    if len(output) != target_size:
        raise ValueError(f"Patched ROM size {len(output)} != BPS target {target_size}")
    result = bytes(output)
    target_crc_actual = zlib.crc32(result) & 0xFFFFFFFF
    if target_crc_actual != target_crc_stored:
        raise ValueError(f"Patched ROM CRC32 mismatch: {target_crc_actual:08x} != {target_crc_stored:08x}")
    return result


def resolve_bps_to_rom(
    vanilla_path: Path,
    bps_path: Path,
    out_rom: Path,
    *,
    flips_bin: Path | None = None,
) -> tuple[Path, str]:
    """Patch vanilla ROM via flips if explicitly found, else built-in Python BPS applier."""
    out_rom.parent.mkdir(parents=True, exist_ok=True)
    flips = flips_bin or (Path(shutil.which("flips")) if shutil.which("flips") else None)
    if flips and flips.is_file():
        proc = subprocess.run(
            [str(flips), "--apply", str(bps_path), str(vanilla_path), str(out_rom)],
            capture_output=True, text=True, check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"flips --apply failed: {(proc.stderr or proc.stdout).strip()}")
    else:
        patched = apply_bps_patch(vanilla_path.read_bytes(), bps_path.read_bytes())
        out_rom.write_bytes(patched)
    return out_rom, sha256_file(out_rom)


def check_rom_static_contracts(rom_bytes: bytes, symbols: dict[str, int] | None = None) -> list[dict]:
    """Static ROM byte guards for P0 bush-cut safety and shadow $6C VRAM target."""
    findings: list[dict] = []
    dummy = {"id": "static_contracts", "kind": "schema"}
    jsl_off = snes_lorom_to_pc(BANK1B_SELECT_BUSH_JSL_PC)
    if jsl_off + 4 <= len(rom_bytes):
        op, lo, hi, bank = rom_bytes[jsl_off:jsl_off + 4]
        target = (bank << 16) | (hi << 8) | lo
        if op != 0x22:
            findings.append(make_finding(
                dummy, "bush_jsl_opcode", "error",
                f"$1B:BEAF opcode is 0x{op:02X}, expected JSL (0x22)",
                "rom:0x0DBEAF",
            ))
        elif bank == 0x34 and target >= WAYWARD_BANK34_FLOOR_PC:
            findings.append(make_finding(
                dummy, "bush_target_bank34_overlap", "error",
                f"Liftables_SelectBushReveal target ${target:06X} sits inside Wayward >= $34BC00",
                "rom:0x0DBEAF",
            ))
        else:
            t_pc = snes_lorom_to_pc(target)
            if t_pc < len(rom_bytes) and rom_bytes[t_pc] in (0x00, 0xFF):
                findings.append(make_finding(
                    dummy, "bush_target_invalid_byte", "error",
                    f"Liftables_SelectBushReveal target ${target:06X} starts with 0x{rom_bytes[t_pc]:02X}",
                    f"rom:0x{target:06X}",
                ))
    if symbols and "LilyPad_UploadTiles" in symbols:
        lp_addr = symbols["LilyPad_UploadTiles"]
        lp_pc = snes_lorom_to_pc(lp_addr)
        window = rom_bytes[lp_pc:lp_pc + 160]
        # LDA.w #$47C0 is A9 C0 47 (or #$4780 is A9 80 47)
        if b"\xA9\xC0\x47" in window or b"\xA9\x80\x47" in window:
            findings.append(make_finding(
                dummy, "lilypad_vram_47c0_overlap", "error",
                "LilyPad_UploadTiles writes VRAM $47C0/$4780 (shadow $6C corruption risk)",
                f"rom:0x{lp_addr:06X}",
            ))
    return findings


class GauntletRuntime(MesenRuntime):
    """Extended MesenRuntime supporting cold Mesen reopen, VRAM/OAM, tile16 and MEM_WATCH."""

    def __init__(self, rom: Path, work: Path, seed: Path | None, deadline: float, artifacts_dir: Path | None = None):
        super().__init__(rom, work, seed, deadline)
        self._root_work = work
        self._reopen_count = 0
        self.artifacts_dir = artifacts_dir

    def w16(self, addr: int, value: int) -> None:
        self.w8(addr, value & 0xFF)
        self.w8(addr + 1, (value >> 8) & 0xFF)

    def set_link_pos(self, x: int, y: int, direction: int | None = None) -> None:
        self._pause()
        self.w16(LINK_X, x)
        self.w16(LINK_Y, y)
        if direction is not None:
            self.w8(LINK_DIR, direction)

    def read_vram(self, byte_addr: int, length: int) -> bytes:
        return bytes(self.bridge.read_block(byte_addr, length, "SnesVideoRam") or b"")

    def read_oam(self) -> bytes:
        return bytes(self.bridge.read_block(OAM_BUF, OAM_BYTES) or b"")

    def read_tilemap_16(self, tx: int, ty: int) -> int:
        offset = ((ty & 0x3F) << 7) | ((tx & 0x3F) << 1)
        return self.u16(TILEMAPA + offset)

    def find_map16_tiles(self, target_tile: int, limit: int = 8) -> list[tuple[int, int]]:
        raw = bytes(self.bridge.read_block(TILEMAPA, TILEMAP_BYTES) or b"")
        hits: list[tuple[int, int]] = []
        for idx in range(0, len(raw) - 1, 2):
            word = raw[idx] | (raw[idx + 1] << 8)
            if word == target_tile:
                cell = idx // 2
                hits.append((cell & 0x3F, cell >> 6))
                if len(hits) >= limit:
                    break
        return hits

    def capture_watch_writes(
        self,
        addrs: list[int],
        action_fn: Callable[[], Any],
        *,
        depth: int = 512,
    ) -> dict[int, list[dict]]:
        self._pause()
        watches: list[tuple[int, int]] = []
        results: dict[int, list[dict]] = {addr: [] for addr in addrs}
        try:
            for addr in addrs:
                reply = self.bridge.mem_watch_add(addr, size=1, depth=depth)
                data = reply.get("data", reply) if isinstance(reply, dict) else {}
                wid = parse_int(data["watch_id"])
                watches.append((addr, wid))
            action_fn()
            for addr, wid in watches:
                blame = self.bridge.mem_blame(watch_id=wid)
                payload = blame.get("data", blame) if isinstance(blame, dict) else {}
                raw_writes = payload.get("writes", []) if isinstance(payload, dict) else []
                results[addr] = [
                    {
                        "pc": parse_int(item.get("pc", 0)),
                        "addr": parse_int(item.get("addr", addr)),
                        "value": parse_int(item.get("value", 0)),
                    }
                    for item in raw_writes
                    if isinstance(item, dict)
                ]
        finally:
            for _addr, wid in watches:
                try:
                    self.bridge.mem_watch_remove(wid)
                except Exception:
                    pass
        return results

    def save_artifact(self, name: str, png_bytes: bytes | None = None) -> Path | None:
        if self.artifacts_dir is None:
            return None
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        data = png_bytes if png_bytes is not None else self.screenshot()
        out = self.artifacts_dir / name
        out.write_bytes(data)
        return out

    def boot_new_game(self, slot: int = 1) -> dict:
        """Boot from empty/clean SRAM through Title -> File Select -> Link's House."""
        self.seed = None
        self.close()
        self._reopen_count += 1
        self.work = self._root_work / f"newgame_{self._reopen_count}"
        self.open()
        fs = self.open_file_select()
        if fs.get("module") != 0x01:
            raise RuntimeError(f"File Select failed to open on fresh SRAM ({fs})")
        for _ in range(max(0, slot - 1)):
            self.tap("Down", 4, 10)
        # Accept slot (triggers registration if empty or file start if populated).
        self.tap("Start", 6, 16)
        for _ in range(24):
            mod = self.u8(MODULE)
            if mod in PLAYABLE:
                break
            if mod == 0x0D:
                self.tap("Start", 6, 16)
            elif mod == 0x01:
                # Name entry or confirm screen: A/Start completes registration.
                self.tap("Start", 6, 12)
                if self.u8(MODULE) == 0x01:
                    self.tap("A", 6, 12)
            elif mod == 0x1B:
                self._leave_spawn_select()
            elif self.u8(MSG_SUB) != 0 or mod == 0x0E:
                self.tap("A", 6, 10)
            else:
                self.step(16)
        self._until(lambda: self._is_settled_playable(quiet_message=False), 1200, 8)
        if self.u8(MODULE) == 0x0E or self.u8(MSG_SUB) != 0:
            self.close_message(dismiss_followups=True)
        return self.probe(shot=True)

    def cold_reopen(
        self,
        seed_sram: bytes | None = None,
        *,
        label: str = "reopen",
        slot: int = 1,
        choice: int = 0,
    ) -> tuple[dict, bytes]:
        """Persist SRAM, shut down Mesen2 completely, relaunch cold, and reload save."""
        sram_blob = seed_sram if seed_sram is not None else self.read_sram()
        if len(sram_blob) != 8192:
            raise RuntimeError(f"Expected 8192B SRAM before cold_reopen, got {len(sram_blob)}")
        self.close()
        self._reopen_count += 1
        sub_work = self._root_work / f"cold_{self._reopen_count}_{label}"
        sub_work.mkdir(parents=True, exist_ok=True)
        seed_file = sub_work / f"{label}.srm"
        seed_file.write_bytes(sram_blob)
        self.work = sub_work
        self.seed = seed_file
        self._booted = False
        self.open()
        fs = self.open_file_select()
        if fs.get("module") != 0x01:
            raise RuntimeError(f"Cold reopen stalled before File Select ({fs})")
        for _ in range(max(0, slot - 1)):
            self.tap("Down", 4, 10)
        resumed = self.reload_file(choice=choice)
        return resumed, self.read_sram()


# ---------------------------------------------------------------- helpers


def _check_black_and_module(
    scenario: dict,
    check: str,
    probe: dict,
    *,
    expected_modules: tuple[int, ...] = PLAYABLE,
) -> list[dict]:
    findings: list[dict] = []
    loc = f"mod:{probe.get('module', 0):02X}/sub:{probe.get('sub', 0):02X} area:{probe.get('area', 0):02X} room:{probe.get('room', 0):03X}"
    if probe.get("module") not in expected_modules:
        findings.append(make_finding(
            scenario, f"{check}_module", "error",
            f"Expected module in {[hex(m) for m in expected_modules]}, got 0x{probe.get('module', 0):02X}",
            loc,
        ))
    if probe.get("forced_blank") or probe.get("bright", 0x0F) == 0x80:
        findings.append(make_finding(
            scenario, f"{check}_forced_blank", "error",
            f"Screen entered forced blank (bright=0x{probe.get('bright', 0):02X})",
            loc,
        ))
    if int(probe.get("black", 0)) > 0:
        findings.append(make_finding(
            scenario, f"{check}_black_scanlines", "error",
            f"Captured {probe.get('black')} leading black scanlines",
            loc,
        ))
    return findings


def _walk_door_until_transition(
    runtime: GauntletRuntime,
    buttons: str,
    *,
    expect_indoors: int,
    max_steps: int = 16,
    frames_per_step: int = 8,
) -> dict:
    for _ in range(max_steps):
        runtime.step(frames_per_step, buttons)
        runtime.step(6)
        probe = runtime.probe(shot=False)
        if probe.get("indoors") == expect_indoors and probe.get("module") in PLAYABLE and probe.get("sub") == 0:
            return runtime.probe(shot=True)
    return runtime.probe(shot=True)


def _walk_overworld_to_area(runtime: GauntletRuntime, target_area: int, start_coords: list[tuple[int, int, str]]) -> dict | None:
    for x, y, direction_btn in start_coords:
        runtime.set_link_pos(x, y)
        for _ in range(18):
            runtime.step(8, direction_btn)
            probe = runtime.probe(shot=False)
            if probe.get("area") == target_area and probe.get("module") in PLAYABLE and probe.get("sub") == 0:
                return runtime.probe(shot=True)
    return None


def _scenario_stub(sid: str, kind: str = "state_contract") -> dict:
    return {"id": sid, "kind": kind}


# ---------------------------------------------------------------- scenarios


def run_fresh_new_game_10min(runtime: GauntletRuntime) -> list[dict]:
    """Fresh New Game -> Link's House/Loom Beach -> OW $50 causeway -> OW $30 KORL/ship -> OW $23 -> D1."""
    sc = _scenario_stub("fresh_new_game_10min")
    findings: list[dict] = []

    p = runtime.boot_new_game(slot=1)
    findings.extend(_check_black_and_module(sc, "new_game_boot", p, expected_modules=(0x07, 0x09)))

    # Exit Link's House ($0104) South onto Loom Beach ($33), then step & re-enter.
    if p.get("room") == 0x0104 and p.get("indoors") == 1:
        beach = _walk_door_until_transition(runtime, "Down", expect_indoors=0, max_steps=18)
        if beach.get("area") != 0x33:
            beach = runtime.exit_overworld(0x0104, 0x33)
        findings.extend(_check_black_and_module(sc, "loom_beach_exit", beach))

    # OW $50 Girl Maku + causeway walk at x=248 (0x00F8), y=1380->1126.
    p50 = runtime.load_overworld(0x0053, 0x50)
    findings.extend(_check_black_and_module(sc, "ow50_load", p50))
    runtime.set_link_pos(0x00F8, 1380)
    walk50 = runtime.hold("Up", 90)
    p50_end = walk50["probe"]
    if walk50.get("black", 0) > 0:
        findings.append(make_finding(sc, "ow50_causeway_black", "error", f"Black scanlines on OW $50 causeway: {walk50['black']}", "area:0x50"))
    if p50_end.get("y", 9999) > 1220:
        findings.append(make_finding(sc, "ow50_causeway_blocked", "error", f"OW $50 causeway stalled at y={p50_end.get('y')} (expected north move <= 1220)", "area:0x50"))

    # OW $30 Kalyxo Docks: verify auto-moored KORL at West Pier tx=14, ty=20 & two-deck ship doors.
    p30 = runtime.load_overworld(0x00FD, 0x30)
    findings.extend(_check_black_and_module(sc, "ow30_docks_load", p30))
    runtime.step(6)
    has_anchor = runtime.u8(KORL_HAS_ANCHOR)
    anchor_area = runtime.u8(KORL_ANCHOR_AREA)
    anchor_x = runtime.u16(KORL_ANCHOR_X)
    anchor_y = runtime.u16(KORL_ANCHOR_Y)
    if has_anchor != 1 or anchor_area != 0x30 or anchor_x != 0x00E4 or anchor_y != 0x0D40:
        findings.append(make_finding(
            sc, "korl_west_pier_moor", "error",
            f"KORL auto-moor mismatch: has_anchor={has_anchor} area=0x{anchor_area:02X} pos=(0x{anchor_x:04X},0x{anchor_y:04X})",
            "area:0x30",
        ))
    # Stand on pier tx=13, ty=20 (0x00D4, 0x0D40) facing East and board with R.
    runtime.set_link_pos(0x00D4, 0x0D40, direction=6)
    runtime.tap("R", 4, 10)
    if runtime.u8(KORL_MOUNTED) != 1:
        findings.append(make_finding(sc, "korl_board_pier", "error", "Pressing R at West Pier did not mount KORL", "area:0x30"))
    else:
        runtime.hold("Right", 18)
        runtime.hold("Left", 24)
        runtime.tap("R", 4, 10)

    # Check two-deck ship doorways [43..44,18] & [43..44,23] on OW $30 -> $AB / $E9.
    for tag, door_x, door_y, expect_room in (
        ("ship_cabin_ab", 43 * 16 + 8, 19 * 16 + 4, 0x00AB),
        ("ship_deck_e9", 43 * 16 + 8, 24 * 16 + 4, 0x00E9),
    ):
        runtime.set_link_pos(door_x, door_y, direction=0)
        ship_in = _walk_door_until_transition(runtime, "Up", expect_indoors=1, max_steps=10)
        if ship_in.get("indoors") != 1 or ship_in.get("room") != expect_room:
            findings.append(make_finding(
                sc, f"{tag}_enter", "error",
                f"Expected indoor room 0x{expect_room:04X}, got mod=0x{ship_in.get('module', 0):02X} room=0x{ship_in.get('room', 0):04X}",
                f"room:0x{expect_room:04X}",
            ))
        else:
            findings.extend(_check_black_and_module(sc, f"{tag}_inside", ship_in, expected_modules=(0x07,)))
            ship_out = runtime.exit_overworld(expect_room, 0x30)
            findings.extend(_check_black_and_module(sc, f"{tag}_exit", ship_out))

    # OW $23 Wayward Village + Link's House + D1 entrance & exit.
    p23 = runtime.load_overworld(0x00FE, 0x23)
    findings.extend(_check_black_and_module(sc, "ow23_wayward_load", p23))
    walk23 = runtime.hold("Left", 24)
    if walk23.get("black", 0) > 0:
        findings.append(make_finding(sc, "ow23_walk_black", "error", f"Wayward walk produced black scanlines: {walk23['black']}", "area:0x23"))

    runtime.enter_entrance(0x01, 0x0104)
    lh_exit = runtime.exit_overworld(0x0104, 0x33)
    findings.extend(_check_black_and_module(sc, "links_house_roundtrip", lh_exit))

    d1_in = runtime.enter_entrance(0x26, 0x004A)
    findings.extend(_check_black_and_module(sc, "d1_enter", d1_in, expected_modules=(0x07,)))
    d1_out = runtime.exit_overworld(0x004A, 0x10)
    findings.extend(_check_black_and_module(sc, "d1_exit", d1_out))
    return findings


def _cut_bush_on_current_screen(runtime: GauntletRuntime, scenario: dict, area: int, tag: str) -> list[dict]:
    findings: list[dict] = []
    bushes = runtime.find_map16_tiles(BUSH_TILE16, limit=6)
    if not bushes:
        findings.append(make_finding(scenario, f"{tag}_no_bush_found", "error", f"No tile16 $0036 bush found in $7E2000 on OW ${area:02X}", f"area:0x{area:02X}"))
        return findings
    # Base origin of current screen in world coords:
    cur = runtime.probe(shot=False)
    base_x = (cur["x"] // 512) * 512
    base_y = (cur["y"] // 512) * 512
    tx, ty = bushes[0]
    bush_wx = base_x + tx * 16 + 8
    bush_wy = base_y + ty * 16 + 16
    if runtime.u8(SWORD_LEVEL) == 0:
        runtime.w8(SWORD_LEVEL, 1)
    runtime.set_link_pos(bush_wx, min(base_y + 500, bush_wy + 12), direction=0)
    runtime.tap("B", 4, 24)
    after = runtime.probe(shot=True)
    findings.extend(_check_black_and_module(scenario, tag, after, expected_modules=(0x09,)))
    after_tile = runtime.read_tilemap_16(tx, ty)
    if after_tile == BUSH_TILE16:
        findings.append(make_finding(
            scenario, f"{tag}_tile_unchanged", "error",
            f"Sword swing on OW ${area:02X} ({tx},{ty}) did not reveal bush (still 0x{after_tile:04X})",
            f"area:0x{area:02X}",
        ))
    return findings


def run_ow_bush_cut_p0(runtime: GauntletRuntime, rom_bytes: bytes | None = None, symbols: dict[str, int] | None = None) -> list[dict]:
    """Overworld bush-cut P0 regression on OW $23 and OW $1B + $1B:BEAF static check."""
    sc = _scenario_stub("ow_bush_cut_p0")
    findings: list[dict] = []
    if rom_bytes is not None:
        findings.extend(check_rom_static_contracts(rom_bytes, symbols))

    runtime.boot()
    p23 = runtime.load_overworld(0x00FE, 0x23)
    findings.extend(_check_black_and_module(sc, "ow23_load", p23))
    findings.extend(_cut_bush_on_current_screen(runtime, sc, 0x23, "ow23_bush_cut"))

    # Walk north from OW $23 border across into OW $1B (castle grounds) so $7E2000 loads cleanly.
    p1b = _walk_overworld_to_area(runtime, 0x1B, [
        (0x07B8, 0x0814, "Up"),
        (0x0700, 0x0814, "Up"),
        (0x0680, 0x0814, "Up"),
        (0x0840, 0x0814, "Up"),
    ])
    if p1b is None:
        runtime.load_overworld(0x0059, 0x0B)
        p1b = _walk_overworld_to_area(runtime, 0x1B, [
            (0x07B8, 0x05EC, "Down"),
            (0x0700, 0x05EC, "Down"),
            (0x0840, 0x05EC, "Down"),
        ])
    if p1b is None:
        findings.append(make_finding(sc, "ow1b_reach", "error", "Could not walk across screen border into OW $1B", "area:0x1B"))
        return findings
    findings.extend(_check_black_and_module(sc, "ow1b_load", p1b))
    findings.extend(_cut_bush_on_current_screen(runtime, sc, 0x1B, "ow1b_bush_cut"))
    return findings


def run_church_walkin_0e_011a(runtime: GauntletRuntime) -> list[dict]:
    """Graveyard Church (OW $0E -> $011A via Ent $5D) exterior walk-in & walk-out."""
    sc = _scenario_stub("church_walkin_0e_011a", kind="entrance_roundtrip")
    findings: list[dict] = []
    runtime.boot()
    p0e = runtime.load_overworld(0x0012, 0x0E)
    findings.extend(_check_black_and_module(sc, "ow0e_load", p0e))
    # Tile $039E on OW $0E -> world X ~ 0x0CF8, Y ~ 0x0288 just south of door.
    runtime.set_link_pos(0x0CF8, 0x0288, direction=0)
    entered = _walk_door_until_transition(runtime, "Up", expect_indoors=1, max_steps=16)
    if entered.get("module") != 0x07 or entered.get("room") != 0x011A:
        findings.append(make_finding(
            sc, "church_walkin_room", "error",
            f"Graveyard Church walk-in landed at mod=0x{entered.get('module', 0):02X} room=0x{entered.get('room', 0):04X}, expected 0x011A",
            "area:0x0E",
        ))
        return findings
    findings.extend(_check_black_and_module(sc, "church_inside", entered, expected_modules=(0x07,)))
    runtime.save_artifact("church_011a_inside.png")

    exited = _walk_door_until_transition(runtime, "Down", expect_indoors=0, max_steps=20)
    if exited.get("area") != 0x0E or exited.get("module") not in (0x09, 0x0B):
        findings.append(make_finding(
            sc, "church_walkout_area", "error",
            f"Church exit landed at area=0x{exited.get('area', 0):02X} mod=0x{exited.get('module', 0):02X}, expected OW 0x0E",
            "room:0x011A",
        ))
    else:
        findings.extend(_check_black_and_module(sc, "church_outside", exited))
        after_nudge = runtime.nudge("Down", 12)
        if after_nudge.get("y") == exited.get("y"):
            findings.append(make_finding(sc, "church_exit_stuck", "warning", "Link did not step away after exiting Church $011A", "area:0x0E"))
    return findings


def run_save_quit_cold_reopen_matrix(runtime: GauntletRuntime) -> list[dict]:
    """Enter -> Exit -> Save & Quit -> cold-reopen for D1, D5, D6, D8, Hall of Secrets, Windmill, + waived D3 safe exit."""
    sc = _scenario_stub("save_quit_cold_reopen_matrix", kind="save_quit_matrix")
    findings: list[dict] = []
    runtime.boot()

    for target in COLD_REOPEN_TARGETS:
        entered = runtime.enter_entrance(target.entrance, target.room)
        if entered.get("module") != 0x07 or entered.get("room") != target.room:
            findings.append(make_finding(
                sc, f"{target.key}_enter", "error",
                f"{target.label} failed enter (mod=0x{entered.get('module', 0):02X} room=0x{entered.get('room', 0):04X})",
                f"room:0x{target.room:04X}",
            ))
            continue
        findings.extend(_check_black_and_module(sc, f"{target.key}_enter", entered, expected_modules=(0x07,)))

        exited = runtime.exit_overworld(target.room, target.parent_map)
        allowed = target.expected_areas or (target.parent_map,)
        if exited.get("area") not in allowed or exited.get("module") not in PLAYABLE:
            findings.append(make_finding(
                sc, f"{target.key}_exit", "error",
                f"{target.label} exit landed at area=0x{exited.get('area', 0):02X} mod=0x{exited.get('module', 0):02X}, expected {[hex(a) for a in allowed]}",
                f"room:0x{target.room:04X}",
            ))
            continue
        findings.extend(_check_black_and_module(sc, f"{target.key}_exit", exited))

        runtime.save_and_quit()
        sram = runtime.read_sram()
        rep = slot_report(sram)
        if not rep["valid"] or not rep["checksum_ok"] or not rep["mirror_ok"]:
            findings.append(make_finding(
                sc, f"{target.key}_sram", "error",
                f"{target.label} invalid SRAM after Save & Quit (valid={rep['valid']} csum=0x{rep['checksum']:04X})",
                f"sram:{target.key}",
            ))
            continue

        reopened, _ = runtime.cold_reopen(sram, label=target.key)
        findings.extend(_check_black_and_module(sc, f"{target.key}_cold_reopen", reopened))

    # Waived D3 Kalyxo Castle safe walk-out checks ($0059, $0055, and room $0032 safe fallback exit).
    for d3 in D3_WAIVED_TARGETS:
        d3_in = runtime.enter_entrance(d3.entrance, d3.room)
        if d3_in.get("module") != 0x07 or d3_in.get("room") != d3.room:
            findings.append(make_finding(sc, f"{d3.key}_enter", "error", f"{d3.label} enter stalled", f"room:0x{d3.room:04X}"))
            continue
        d3_out = runtime.exit_overworld(d3.room, d3.parent_map)
        findings.extend(_check_black_and_module(sc, f"{d3.key}_exit", d3_out))

    # Room $0032 safe walk-out check (waived collision room must still allow safe exit back to OW $0B).
    d3_0032_out = runtime.exit_overworld(0x0032, 0x0B)
    if d3_0032_out.get("area") != 0x0B or d3_0032_out.get("module") not in PLAYABLE:
        findings.append(make_finding(
            sc, "d3_room_0032_safe_exit", "error",
            f"Waived D3 room $0032 safe exit failed (area=0x{d3_0032_out.get('area', 0):02X}, mod=0x{d3_0032_out.get('module', 0):02X})",
            "room:0x0032",
        ))
    else:
        findings.extend(_check_black_and_module(sc, "d3_room_0032_safe_exit", d3_0032_out))
    return findings


def run_uw_shadow_6c_visual(runtime: GauntletRuntime, rom_bytes: bytes | None = None, symbols: dict[str, int] | None = None) -> list[dict]:
    """Underworld shadow $6C visual & VRAM $47C0 check (confirming b9522e5b eliminated brown-disk OAM)."""
    sc = _scenario_stub("uw_shadow_6c_visual")
    findings: list[dict] = []
    if rom_bytes is not None:
        findings.extend(check_rom_static_contracts(rom_bytes, symbols))

    runtime.boot()
    d1 = runtime.enter_entrance(0x26, 0x004A)
    findings.extend(_check_black_and_module(sc, "uw_enter_d1", d1, expected_modules=(0x07,)))
    baseline_vram = runtime.read_vram(VRAM_SHADOW_6C_BYTE, VRAM_SHADOW_6C_LEN)

    d5 = runtime.enter_entrance(0x34, 0x00DB)
    findings.extend(_check_black_and_module(sc, "uw_enter_d5", d5, expected_modules=(0x07,)))
    runtime.step(16)
    vram_after = runtime.read_vram(VRAM_SHADOW_6C_BYTE, VRAM_SHADOW_6C_LEN)
    oam = runtime.read_oam()
    runtime.save_artifact("uw_shadow_6c_d5.png")

    if len(vram_after) != VRAM_SHADOW_6C_LEN:
        findings.append(make_finding(
            sc, "shadow_vram_read", "error",
            f"Expected {VRAM_SHADOW_6C_LEN} bytes from VRAM $47C0, got {len(vram_after)}",
            "vram:0x47C0",
        ))
    elif baseline_vram and len(baseline_vram) == VRAM_SHADOW_6C_LEN and vram_after != baseline_vram:
        # Check if solid brown/filled disk pattern appeared (non-empty opaque overwrite of shadow tiles).
        findings.append(make_finding(
            sc, "shadow_vram_47c0_clobbered", "error",
            "VRAM $47C0 (CHR $7C/$7D lower shadow $6C) changed across UW rooms (brown-disk OAM risk)",
            "vram:0x47C0",
        ))
    if not oam or len(oam) < 512:
        findings.append(make_finding(sc, "shadow_oam_read", "warning", "Could not capture OAM buffer during shadow $6C check", "wram:0x7E0800"))
    return findings


def run_returning_b58_handheld(runtime: GauntletRuntime, b58_save: Path | None) -> list[dict]:
    """Returning b58 handheld save: Flute >= $05 -> Sky pin 8, Swordsmith's Hut dual swords, cold reopen."""
    sc = _scenario_stub("returning_b58_handheld", kind="save_quit_matrix")
    findings: list[dict] = []
    if b58_save is None or not b58_save.is_file():
        findings.append(make_finding(
            sc, "b58_save_missing", "error",
            f"Returning b58 save fixture missing (pass --b58-save; default {B58_DEFAULT_REL})",
            "save:b58",
        ))
        return findings

    actual_sha = sha256_file(b58_save)
    if actual_sha != B58_EXPECTED_SHA256:
        findings.append(make_finding(
            sc, "b58_save_sha_mismatch", "warning",
            f"b58 save SHA-256 {actual_sha[:12]} differs from canonical {B58_EXPECTED_SHA256[:12]}",
            f"save:{b58_save.name}",
        ))

    resumed, _ = runtime.cold_reopen(b58_save.read_bytes(), label="b58_initial", slot=1)
    findings.extend(_check_black_and_module(sc, "b58_boot", resumed))
    if runtime.u8(FLUTE) < 0x04:
        findings.append(make_finding(sc, "b58_flute_precondition", "error", f"b58 Flute=0x{runtime.u8(FLUTE):02X}, expected >= 0x04", "sram:0x7EF34C"))

    # Step onto Wayward OW $23 so Beta1_GrantLateSongsAndSky grants Sky pin 8 & Flute >= $06.
    p23 = runtime.load_overworld(0x00FE, 0x23)
    findings.extend(_check_black_and_module(sc, "b58_ow23", p23))
    runtime.step(6)
    if runtime.u8(SKY_SOARING_LEARNED) != SKY_SOARING_TOKEN or runtime.u8(FLUTE) < 0x06:
        findings.append(make_finding(
            sc, "b58_sky_pin8_grant", "error",
            f"Expected SkySoaring=0xA5 & Flute>=6 on OW $23, got 0x{runtime.u8(SKY_SOARING_LEARNED):02X} / 0x{runtime.u8(FLUTE):02X}",
            "sram:0x7EF3B2",
        ))
    else:
        # Exercise Song 3 Soaring -> Mode 7 map -> R world toggle -> Sky Pin 8 landing ($8C).
        runtime.w8(ITEM_CURSOR, 0x0D)
        runtime.w8(CURRENT_SONG, 3)
        if runtime.u8(TRAVEL_SPOTS) == 0:
            runtime.w8(TRAVEL_SPOTS, 0x01)
        runtime.tap("Y", 4, 16)
        runtime._until(lambda: runtime.u8(MODULE) == 0x0E and runtime.u8(SUB) == 0x0A, 320, 4)
        if runtime.u8(MODULE) == 0x0E and runtime.u8(SUB) == 0x0A:
            runtime.tap("R", 4, 24)
            runtime._until(lambda: runtime.u8(BRIGHT) == 0x0F, 120, 4)
            for _ in range(10):
                if runtime.u8(FLUTE_CURSOR) == 7:
                    break
                runtime.tap("Right", 3, 6)
            if runtime.u8(FLUTE_CURSOR) != 7 or runtime.u8(SOARING_VIEW_WORLD) != 2:
                findings.append(make_finding(
                    sc, "b58_soaring_sky_pin8_select", "error",
                    f"Could not select Lyra Sea Sky pin 8 (view={runtime.u8(SOARING_VIEW_WORLD)} cursor={runtime.u8(FLUTE_CURSOR)})",
                    "area:0x23",
                ))
            else:
                runtime.tap("A", 4, 16)
                runtime._until(lambda: runtime.u8(AREA) == 0x8C and runtime.u8(MODULE) in PLAYABLE and runtime.u8(SUB) == 0, 420, 4)
                sky = runtime.probe(shot=True)
                if sky.get("area") != 0x8C:
                    findings.append(make_finding(sc, "b58_soaring_sky_land", "error", f"Soaring pin 8 landed at area=0x{sky.get('area', 0):02X}, expected 0x8C", "area:0x8C"))
                else:
                    findings.extend(_check_black_and_module(sc, "b58_soaring_sky_land", sky))
        else:
            findings.append(make_finding(sc, "b58_soaring_map_open", "error", f"Song 3 did not open Mode 7 map (mod=0x{runtime.u8(MODULE):02X})", "area:0x23"))

    # Enter Swordsmith's Hut ($0121) so Beta1_HandleHeavySwordSmith grants & reforges dual swords.
    smith_in = runtime.enter_entrance(0x64, 0x0121)
    findings.extend(_check_black_and_module(sc, "b58_smiths_hut", smith_in, expected_modules=(0x07,)))
    runtime.step(8)
    swords_flags = runtime.u8(SWORD_SLOT_FLAGS)
    story_blade = runtime.u8(SWORD_STORY_BLADE)
    if (swords_flags & SWORD_FLAG_HEAVY_OWNED) == 0 or (swords_flags & SWORD_FLAG_HEAVY_REFORGED) == 0 or story_blade == 0:
        findings.append(make_finding(
            sc, "b58_dual_swords", "error",
            f"Swordsmith dual-sword check failed: SwordSlotFlags=0x{swords_flags:02X} SwordStoryBlade={story_blade}",
            "sram:0x7EF3BD",
        ))

    runtime.save_and_quit()
    sram_saved = runtime.read_sram()
    reopened, _ = runtime.cold_reopen(sram_saved, label="b58_cold_persist", slot=1)
    findings.extend(_check_black_and_module(sc, "b58_cold_reopen", reopened))
    if runtime.u8(SKY_SOARING_LEARNED) != SKY_SOARING_TOKEN or (runtime.u8(SWORD_SLOT_FLAGS) & 0x05) != 0x05:
        findings.append(make_finding(
            sc, "b58_cold_persist", "error",
            f"b58 upgrades lost on cold reopen: Sky=0x{runtime.u8(SKY_SOARING_LEARNED):02X} SwordFlags=0x{runtime.u8(SWORD_SLOT_FLAGS):02X}",
            "sram:0x7EF3B2",
        ))
    return findings


def _expect_sfx_write(
    scenario: dict,
    check: str,
    writes_by_addr: dict[int, list[dict]],
    addr: int,
    expected_val: int,
    location: str,
) -> list[dict]:
    vals = [w["value"] & 0xFF for w in writes_by_addr.get(addr, [])]
    if expected_val not in vals:
        return [make_finding(
            scenario, check, "error",
            f"Expected SFX 0x{expected_val:02X} written to ${addr:06X}, observed {[hex(v) for v in vals]}",
            location,
        )]
    return []


def run_epona_x512_and_sfx_checklist(runtime: GauntletRuntime) -> list[dict]:
    """OW $00 Epona x=512 gallop camera check + KORL & Ocarina SFX checklist via MEM_WATCH_WRITES."""
    sc = _scenario_stub("epona_x512_and_sfx_checklist")
    findings: list[dict] = []
    runtime.boot()

    # 1. OW $00 Epona x=512..656 gallop camera check.
    p00 = runtime.load_overworld(0x0003, 0x00)
    findings.extend(_check_black_and_module(sc, "ow00_load", p00))
    runtime.w8(MASK, 0x09)
    runtime.set_link_pos(440, 640, direction=6)
    samples: list[tuple[int, int, int]] = []
    for _ in range(18):
        runtime.step(4, "Right,A")
        lx = runtime.u16(LINK_X)
        bg2h = runtime.u16(BG2H)
        samples.append((lx, bg2h, lx - bg2h))
        if lx >= 656:
            break
    runtime.save_artifact("epona_ow00_x512.png")
    crossed = [s for s in samples if s[0] >= 512]
    if not crossed:
        findings.append(make_finding(sc, "epona_x512_not_crossed", "error", f"Epona did not reach x>=512 from 440 (max={max(s[0] for s in samples)})", "area:0x00"))
    else:
        bad = [s for s in crossed if not (16 <= s[2] <= 224)]
        if bad:
            findings.append(make_finding(
                sc, "epona_x512_camera_drift", "error",
                f"Epona screen X (LINK_X - BG2H) drifted out of [16,224] past x=512: {bad[:4]}",
                "area:0x00",
            ))

    # 2. KORL SFX checklist on OW $30 ($25 board, $20 sail, $21 dock, $3C no-flippers dismount block).
    runtime.w8(MASK, 0x00)
    runtime.load_overworld(0x00FD, 0x30)
    runtime.step(6)
    runtime.set_link_pos(0x00D4, 0x0D40, direction=6)
    board_writes = runtime.capture_watch_writes([SFX2], lambda: runtime.tap("R", 4, 12))
    findings.extend(_expect_sfx_write(sc, "korl_sfx_board", board_writes, SFX2, 0x25, "Masks/korl_mount.asm:733"))
    sail_writes = runtime.capture_watch_writes([SFX2], lambda: (runtime.step(6, "A,Right"), runtime.step(8)))
    findings.extend(_expect_sfx_write(sc, "korl_sfx_sail", sail_writes, SFX2, 0x20, "Masks/korl_mount.asm:569"))
    runtime.w8(FLIPPERS, 0x00)
    runtime.set_link_pos(0x0110, 0x0D40, direction=6)
    block_writes = runtime.capture_watch_writes([SFX2], lambda: runtime.tap("R", 4, 12))
    findings.extend(_expect_sfx_write(sc, "korl_sfx_dismount_block", block_writes, SFX2, 0x3C, "Masks/korl_mount.asm:738"))
    runtime.set_link_pos(0x00E4, 0x0D40, direction=4)
    dock_writes = runtime.capture_watch_writes([SFX2], lambda: runtime.tap("R", 4, 12))
    findings.extend(_expect_sfx_write(sc, "korl_sfx_dock", dock_writes, SFX2, 0x21, "Masks/korl_mount.asm:708"))

    # 3. Ocarina SFX checklist (Songs 1-6 + BGM duck $F2).
    runtime.w8(FLUTE, 0x06)
    runtime.w8(TRAVEL_SPOTS, 0x01)
    runtime.w8(SIDE_QUEST2, runtime.u8(SIDE_QUEST2) | SIDEQUEST2_EPONA_SONG)
    ocarina_specs = (
        (1, SFX2, 0x13, "ocarina_sfx_healing"),
        (2, SFX2, 0x2F, "ocarina_sfx_storms"),
        (3, SFX2, 0x3E, "ocarina_sfx_soaring"),
        (4, SFX3, 0x27, "ocarina_sfx_time"),
        (5, SFX1, 0x19, "ocarina_sfx_secrets"),
        (6, SFX1, 0x1B, "ocarina_sfx_epona"),
    )
    for song_idx, q_addr, sfx_val, check_id in ocarina_specs:
        runtime.w8(ITEM_CURSOR, 0x0D)  # Ocarina equipped slot
        runtime.w8(CURRENT_SONG, song_idx)
        runtime.w8(SONG_FLAG, 0x00)
        writes = runtime.capture_watch_writes([SFX_BGM, q_addr], lambda: runtime.tap("Y", 4, 18))
        findings.extend(_expect_sfx_write(sc, check_id, writes, q_addr, sfx_val, f"Items/ocarina.asm:song{song_idx}"))
        if song_idx == 1:
            findings.extend(_expect_sfx_write(sc, "ocarina_bgm_duck", writes, SFX_BGM, 0xF2, "Items/ocarina.asm:207"))
        if runtime.u8(MODULE) == 0x0E:
            runtime.tap("B", 4, 12)
    return findings


GAUNTLET_SCENARIOS: dict[str, tuple[str, Callable[..., list[dict]]]] = {
    "fresh_new_game_10min": ("Fresh New Game first 10 min on controller input (OW $50 -> OW $30 -> OW $23 -> Link's House -> D1)", run_fresh_new_game_10min),
    "ow_bush_cut_p0": ("Overworld bush-cut P0 regression ($1B:BEAF / $34BC00 + OW $23/$1B live cut)", run_ow_bush_cut_p0),
    "church_walkin_0e_011a": ("Graveyard Church (OW $0E -> $011A) exterior walk-in & walk-out", run_church_walkin_0e_011a),
    "save_quit_cold_reopen_matrix": ("Enter -> exit -> Save & Quit -> cold-reopen matrix + waived D3 ($0032) safe exit", run_save_quit_cold_reopen_matrix),
    "uw_shadow_6c_visual": ("Underworld shadow $6C VRAM $47C0 & visual OAM check", run_uw_shadow_6c_visual),
    "returning_b58_handheld": ("Returning b58 handheld save (Sky pin 8 + Swordsmith's Hut dual swords + cold reopen)", run_returning_b58_handheld),
    "epona_x512_and_sfx_checklist": ("OW $00 Epona x=512 gallop camera check + KORL/Ocarina SFX checklist", run_epona_x512_and_sfx_checklist),
}


def run_gauntlet(
    runtime: GauntletRuntime,
    *,
    selected: list[str],
    rom_bytes: bytes | None = None,
    symbols: dict[str, int] | None = None,
    b58_save: Path | None = None,
    rom_sha: str | None = None,
    baseline: dict | None = None,
) -> dict:
    findings: list[dict] = []
    passed = 0
    failed = 0
    for sid in selected:
        _desc, fn = GAUNTLET_SCENARIOS[sid]
        if sid == "ow_bush_cut_p0":
            sf = fn(runtime, rom_bytes=rom_bytes, symbols=symbols)
        elif sid == "uw_shadow_6c_visual":
            sf = fn(runtime, rom_bytes=rom_bytes, symbols=symbols)
        elif sid == "returning_b58_handheld":
            sf = fn(runtime, b58_save=b58_save)
        else:
            sf = fn(runtime)
        findings.extend(sf)
        if any(item["severity"] in ("error", "critical") for item in sf):
            failed += 1
        else:
            passed += 1
    classified = classify(findings, baseline)
    return build_report(SUITE_NAME, rom_sha, len(selected), passed, failed, classified)


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Option 1 Pre-Ship Gauntlet harness for Beta 1.")
    ap.add_argument("--rom", type=Path, help="Patched target ROM (.sfc). Optional if --vanilla and --bps are provided.")
    ap.add_argument("--vanilla", type=Path, help="Clean unheadered US 1.0 ALTTP .sfc (with --bps).")
    ap.add_argument("--bps", type=Path, help="Beta 1 .bps patch to apply onto --vanilla into temp dir.")
    ap.add_argument("--symbols", type=Path, help="Optional WLA .sym file matching the target ROM.")
    ap.add_argument("--b58-save", type=Path, default=REPO / B58_DEFAULT_REL, help="Returning handheld b58 .srm fixture.")
    ap.add_argument("--scenario", action="append", dest="scenarios", help="Subset scenario id (repeatable).")
    ap.add_argument("--baseline", type=Path, help="Optional baseline report JSON.")
    ap.add_argument("--report", type=Path, help="Write JSON report to path.")
    ap.add_argument("--artifacts-dir", type=Path, help="Optional directory to keep screenshots/artifacts.")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    ap.add_argument("--timeout", type=float, default=600.0)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="Validate CLI args, scenario registry, and optional ROM static contracts without Mesen2.")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_arg_parser()
    args = ap.parse_args(argv)

    selected = list(args.scenarios) if args.scenarios else list(GAUNTLET_SCENARIOS.keys())
    unknown = [sid for sid in selected if sid not in GAUNTLET_SCENARIOS]
    if unknown:
        print(json.dumps({"error": f"unknown gauntlet scenarios: {unknown}"}), file=sys.stderr)
        return 2

    if args.dry_run:
        static_findings: list[dict] = []
        rom_sha: str | None = None
        if args.rom and args.rom.is_file():
            raw = args.rom.read_bytes()
            rom_sha = hashlib.sha256(raw).hexdigest()
            syms = load_wla_symbols(args.symbols, expected_sha256=rom_sha) if args.symbols and args.symbols.is_file() else {}
            static_findings = check_rom_static_contracts(raw, syms)
        classified = classify(static_findings, None)
        report = build_report(SUITE_NAME, rom_sha, len(selected), len(selected) if not static_findings else 0, 1 if static_findings else 0, classified)
        report["scenarios"] = {sid: GAUNTLET_SCENARIOS[sid][0] for sid in selected}
        output = json.dumps(report, indent=2) if args.format == "json" else format_text(report)
        print(output)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return 1 if static_findings else 0

    with tempfile.TemporaryDirectory(prefix="oos_b1_gauntlet_") as tmp:
        work = Path(tmp)
        rom_path = args.rom
        if args.bps and args.vanilla:
            rom_path, rom_sha = resolve_bps_to_rom(args.vanilla, args.bps, work / "patched_b68.sfc")
        elif rom_path and rom_path.is_file():
            rom_sha = sha256_file(rom_path)
        else:
            print("error: provide either --rom <path> or both --vanilla <path> and --bps <path>", file=sys.stderr)
            return 2

        rom_bytes = rom_path.read_bytes()
        symbols = discover_symbols(rom_path, rom_sha, explicit=args.symbols)
        baseline = suite.load_json(args.baseline) if args.baseline else None
        deadline = time.monotonic() + float(args.timeout)
        runtime = GauntletRuntime(rom_path, work / "runtime", None, deadline, artifacts_dir=args.artifacts_dir)
        try:
            runtime.open()
            report = run_gauntlet(
                runtime,
                selected=selected,
                rom_bytes=rom_bytes,
                symbols=symbols,
                b58_save=args.b58_save,
                rom_sha=rom_sha,
                baseline=baseline,
            )
        finally:
            runtime.close()

    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2) if args.format == "json" else format_text(report))
    return exit_code(report, baseline_set=baseline is not None, strict=args.strict)


if __name__ == "__main__":
    raise SystemExit(main())
