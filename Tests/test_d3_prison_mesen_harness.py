#!/usr/bin/env python3
"""Headless Mesen2-OOS 4-loop playable-loop walkthrough for D3 Kalyxo Castle & Prison.

Exercises the complete D3 redesign & prison escape sequence with real controller
inputs, natural transitions, and damage enabled inside an isolated NativeSession
(never touching Roms/, DevBuilds/, .yazeproj/rom, or oos-rc-play):

  Loop 1 - Castle flow & pre-escape gates:
    * $59 (Ent $2B) carpet -> TL & BR Warp -> $49 -> $48 TR stepped Z-bridge -> $49
    * $39 lightning barrier blocks normal Link and Stone Mask Link -> 02_39_gate_blocked.png
    * $56 TR East aisle reaches $57
    * Outdoor Ent $32 and $80<->$55 warp pads blocked pre-escape

  Loop 2 - Meadow Blade capture, $1CC taunt, & cell $65 + Thief $1CF:
    * $56 chest $FB1 -> dismiss Farore -> walk south into $56 SW hall
    * 2 guards march in, $1CC taunt displays (03_56_taunt_1cc.png), Sword 2->0,
      CastleAmbushFlags=$21, mirror fade lands in $65 (X=$0AD0, Y=$0D18)
    * Verify $65 V20 art & 0x6E wall holes, keyblock refuses, [A] talks to $C4
      Thief -> $1CF hint displays & dismisses (04_65_cell_thief_1cf.png)

  Loop 3 - Shrink, $64 patrol catch, unarmed checkpointing, & cold reopen:
    * Shrink at $65 pad -> verify Moosh ($02B2=7) blocked at Minish crack -> crawl
      as Minish ($02B2=5) into $64 (0x6E wood tables + 2 patrolling Blue Soldiers,
      05_64_patrol_tables.png)
    * Get caught by patrol -> native fade reset to $65 unarmed (Sword=0, flags=$21)
    * Retry & sneak past patrols into $54 -> grow at SW pad (X=$0878, Y=$0B80) ->
      reclaim blade at $54 plinth (Sword 0->2, silent, flags=$29, sheet $52->$36,
      06_54_reclaim_blade.png)
    * Save&Quit + cold disk-SRAM reopen (AND/OR Death/Continue) BEFORE leaving $55 ->
      verify Link wakes unarmed in $65 (Sword=0, flags=$21) and Thief is back

  Loop 4 - Full escape, $1D1 notice, & post-escape unlocks:
    * Complete $65 -> $64 -> $54 reclaim -> $55 -> exit south outdoors -> verify
      CastleAmbushFlags=$2B, SpawnPoint=Sanctuary, $1D1 notice appears once
      (07_0b_escape_1d1.png), and does NOT repeat after Save&Quit + cold reopen
    * Verify Ent $32 & $80<->$55 warp pads work post-escape
    * Verify $39 lightning gate admits Link into boss chamber $29 (08_39_gate_open.png)

Usage:
  MESEN2_OOS_ROOT=/Users/scawful/src/hobby/mesen2-oos python3 Tests/test_d3_prison_mesen_harness.py --dry-run
  MESEN2_OOS_ROOT=/Users/scawful/src/hobby/mesen2-oos python3 Tests/test_d3_prison_mesen_harness.py \\
      --rom /Users/scawful/src/hobby/oracle-of-secrets-scratch/d3-kalyxo-prison-20261124/d3_candidate_assembled.sfc
"""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from typing import Any, Callable
import unittest

sys.dont_write_bytecode = True

os.environ.setdefault("MESEN2_OOS_ROOT", "/Users/scawful/src/hobby/mesen2-oos")

REPO = Path(__file__).resolve().parents[1]
SCRATCH_ROOT = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/d3-prison-mesen-walkthrough")
DEFAULT_ROM = SCRATCH_ROOT / "d3_candidate_assembled.sfc"
DEFAULT_SYM = SCRATCH_ROOT / "d3_candidate_assembled.sym"
DEFAULT_WORK = SCRATCH_ROOT / "mesen_walkthrough"
DEFAULT_PROOF_DIR = SCRATCH_ROOT / "proof_shots"
DEFAULT_BRAIN_DIR: Path | None = None

for _p in (REPO / "Tests" / "native", REPO / "Scripts" / "Agents", REPO / "Scripts" / "Build"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import generate_showcase_srm as gsrm  # noqa: E402
from scene_director import srm as srm_mod  # noqa: E402
import suite_runner as sr  # noqa: E402

SHOT_NAMES = (
    ("01_59_flow.png", "Kalyxo Castle 59 royal carpet and 48 bridge flow"),
    ("02_39_gate_blocked.png", "Pre-escape 39 lightning gate blocks normal and Stone Mask"),
    ("03_56_taunt_1cc.png", "56 SW hall guard ambush and 1CC taunt box"),
    ("04_65_cell_thief_1cf.png", "65 V20 cell art holes and Thief 1CF hint"),
    ("05_64_patrol_tables.png", "64 Minish Link passing wood tables and Blue patrols"),
    ("06_54_reclaim_blade.png", "54 Armory grow pad and plinth blade reclaim"),
    ("07_0b_escape_1d1.png", "0B Castle escape landing and 1D1 notice box"),
    ("08_39_gate_open.png", "Post-escape 39 lightning gate open into 29 boss"),
)

# WRAM & SRAM addresses verified against Core/sram.asm & Core/symbols.asm
ADDR = {
    "MODULE": 0x7E0010,
    "SUB": 0x7E0011,
    "BRIGHT": 0x7E0013,
    "FRAME": 0x7E001A,
    "INDOORS": 0x7E001B,
    "LINK_Y": 0x7E0020,
    "LINK_X": 0x7E0022,
    "LINK_DIR": 0x7E002F,
    "CLOAK": 0x7E0055,
    "LINK_STATE": 0x7E005D,
    "AREA": 0x7E008A,
    "ROOM": 0x7E00A0,
    "PREV_ROOM": 0x7E00A2,
    "QUADRANT": 0x7E00A9,
    "SUBSUB": 0x7E00B0,
    "LINK_GFX": 0x7E00BC,
    "ENTRANCE": 0x7E010E,
    "CONT": 0x7E010A,
    "EQUIPPED_Y": 0x7E0202,
    "MASK": 0x7E02B2,
    "DUNGEON": 0x7E040C,
    "CUR_ROOM": 0x7E048E,
    "RESPAWN": 0x7E04AA,
    "MSG_SUB": 0x7E1CD8,
    "MESSAGE": 0x7E1CF0,
    "SPR_Y_LO": 0x7E0D00,
    "SPR_X_LO": 0x7E0D10,
    "SPR_Y_HI": 0x7E0D20,
    "SPR_X_HI": 0x7E0D30,
    "SPR_STATE": 0x7E0DD0,
    "SPR_KIND": 0x7E0E20,
    "SPR_SUBTYPE": 0x7E0E30,
    "SPR_HP": 0x7E0E50,
    "AMBIENT_0B": 0x7EF28B,
    "AMBUSH_FLAGS": 0x7EF306,
    "GAME_STATE": 0x7EF3C5,
    "OOSPROG2": 0x7EF3C6,
    "SPAWN_POINT": 0x7EF3C8,
    "WORLD": 0x7EF3CA,
    "FOLLOWER": 0x7EF3CC,
    "OOSPROG": 0x7EF3D6,
    "STONE_MASK": 0x7EF352,
    "SWORD": 0x7EF359,
    "HP_MAX": 0x7EF36C,
    "HP_CUR": 0x7EF36D,
    "KEYS": 0x7EF36F,
    "BOUND_MASK": 0x7EF3A8,
}

# Sanctuary spawn value & ambush bitmasks (verified in Core/sram.asm:210-217)
SPAWN_LINKS_HOUSE = 0x00
SPAWN_SANCTUARY = 0x01
SPAWN_PRISON = 0x02
SPAWN_THRONE = 0x04

AMBUSH_CAPTURED = 0x01
AMBUSH_ESCAPED = 0x02
AMBUSH_PENDING = 0x04
AMBUSH_RECLAIMED = 0x08
AMBUSH_SWORD_SHIFT = 4  # bits 4..7 hold confiscated sword tier (e.g. Master Sword 2 -> $20)

SYM_RE = re.compile(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$")


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def assert_safe_path(path: Path) -> None:
    resolved = path.resolve()
    parts = set(resolved.parts)
    if (
        "Oracle-of-Secrets.yazeproj" in str(resolved)
        or "Roms" in parts
        or "DevBuilds" in parts
        or "oos-rc-play" in str(resolved)
        or resolved.parent == Path("/Users/scawful/src/hobby/oracle-of-secrets")
    ):
        raise ValueError(f"Refusing protected path: {resolved}")


def parse_sym_file(path: Path) -> dict[str, int]:
    syms: dict[str, int] = {}
    if not path.is_file():
        return syms
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = SYM_RE.match(raw.strip())
        if m:
            bank, addr, name = m.groups()
            syms[name] = (int(bank, 16) << 16) | int(addr, 16)
    return syms


def build_d3_seed_srm(out_path: Path) -> Path:
    """Create a clean 8192-byte seed SRM ready for D3 castle/prison playtest."""
    u8, u16 = gsrm._common_showcase_kit()
    u8[ADDR["GAME_STATE"]] = 0x03       # FaroreRescued
    u8[ADDR["WORLD"]] = 0x00            # Light World
    u8[ADDR["SPAWN_POINT"]] = SPAWN_SANCTUARY
    u8[ADDR["SWORD"]] = 0x02            # Master Sword
    u8[ADDR["STONE_MASK"]] = 0x01       # Owned Stone Mask
    u8[ADDR["BOUND_MASK"]] = 0x05       # Stone Mask bound to R ($7EF3A8 = 5)
    u8[ADDR["AMBUSH_FLAGS"]] = 0x00     # Fresh D3 prison sequence
    u8[ADDR["KEYS"]] = 0x09             # Small keys ready for dungeon doors/blocks
    u8[ADDR["HP_MAX"]] = 0x80
    u8[ADDR["HP_CUR"]] = 0x80

    slot = gsrm.build_slot_block("DTHREE", u8, u16)
    blank = bytearray(srm_mod.BLOCK_SIZE)
    srm_bytes = bytearray(srm_mod.SRM_SIZE)
    srm_bytes[0:0x500] = slot
    srm_bytes[0x500:0xA00] = blank
    srm_bytes[0xA00:0xF00] = blank
    srm_bytes[0xF00:0x1400] = slot
    assert len(srm_bytes) == srm_mod.SRM_SIZE
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(bytes(srm_bytes))
    return out_path


class D3WalkthroughRuntime:
    """Wrapper over MesenRuntime with room navigation, sprite inspection, & PNG capture."""

    def __init__(
        self,
        rom: Path,
        work: Path,
        seed_srm: Path,
        brain_dir: Path | None,
        proof_dir: Path,
        deadline: float = 900.0,
    ) -> None:
        assert_safe_path(rom)
        assert_safe_path(work)
        assert_safe_path(proof_dir)
        self.rom = rom
        self.work = work
        self.seed_srm = seed_srm
        self.brain_dir = brain_dir
        self.proof_dir = proof_dir
        self.deadline = deadline
        self.rt: sr.MesenRuntime | None = None
        self.captures: dict[str, str] = {}
        self.log_events: list[dict[str, Any]] = []

    def open_session(self, tag: str, srm_path: Path | None = None) -> sr.MesenRuntime:
        self.close_session()
        run_dir = self.work / tag
        seed = srm_path or self.seed_srm
        self.rt = sr.MesenRuntime(self.rom, run_dir, seed, self.deadline).open()
        return self.rt

    def close_session(self) -> None:
        if self.rt is not None:
            self.rt.close()
            self.rt = None

    def __enter__(self) -> "D3WalkthroughRuntime":
        self.proof_dir.mkdir(parents=True, exist_ok=True)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close_session()

    @property
    def cur(self) -> sr.MesenRuntime:
        if self.rt is None:
            raise RuntimeError("No active MesenRuntime session")
        return self.rt

    def xy(self) -> tuple[int, int]:
        return self.cur.u16(ADDR["LINK_X"]), self.cur.u16(ADDR["LINK_Y"])

    def room(self) -> int:
        return self.cur.u16(ADDR["ROOM"])

    def module(self) -> tuple[int, int]:
        return self.cur.u8(ADDR["MODULE"]), self.cur.u8(ADDR["SUB"])

    def sprites(self) -> list[dict[str, int]]:
        out: list[dict[str, int]] = []
        for slot in range(16):
            st = self.cur.u8(ADDR["SPR_STATE"] + slot)
            if not st:
                continue
            x = self.cur.u8(ADDR["SPR_X_LO"] + slot) | (self.cur.u8(ADDR["SPR_X_HI"] + slot) << 8)
            y = self.cur.u8(ADDR["SPR_Y_LO"] + slot) | (self.cur.u8(ADDR["SPR_Y_HI"] + slot) << 8)
            out.append({
                "slot": slot,
                "state": st,
                "kind": self.cur.u8(ADDR["SPR_KIND"] + slot),
                "subtype": self.cur.u8(ADDR["SPR_SUBTYPE"] + slot),
                "x": x,
                "y": y,
                "hp": self.cur.u8(ADDR["SPR_HP"] + slot),
            })
        return out

    def record(self, step_name: str, **details: Any) -> None:
        entry = {
            "step": step_name,
            "room": f"0x{self.room():02X}",
            "mod": [self.cur.u8(ADDR["MODULE"]), self.cur.u8(ADDR["SUB"])],
            "x": f"0x{self.cur.u16(ADDR['LINK_X']):04X}",
            "y": f"0x{self.cur.u16(ADDR['LINK_Y']):04X}",
            "flags": f"0x{self.cur.u8(ADDR['AMBUSH_FLAGS']):02X}",
            "sword": self.cur.u8(ADDR["SWORD"]),
            "mask": self.cur.u8(ADDR["MASK"]),
            **details,
        }
        self.log_events.append(entry)
        trace_path = self.work / "walkthrough_trace.jsonl"
        with trace_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        print(f"[TRACE] {entry}", flush=True)

    def snap(self, filename: str) -> str:
        png = self.cur.screenshot()
        proof_path = self.proof_dir / filename
        proof_path.parent.mkdir(parents=True, exist_ok=True)
        proof_path.write_bytes(png)
        primary_path = proof_path
        if self.brain_dir is not None:
            brain_path = self.brain_dir / filename
            brain_path.parent.mkdir(parents=True, exist_ok=True)
            brain_path.write_bytes(png)
            primary_path = brain_path
        self.captures[filename] = str(primary_path)
        print(f"[SNAP] {filename} ({len(png)} B)", flush=True)
        return str(primary_path)

    def walk_to_axis(
        self,
        axis: str,
        target: int,
        *,
        tol: int = 4,
        max_steps: int = 80,
        step_frames: int = 6,
        stop_pred: Callable[[], bool] | None = None,
    ) -> bool:
        """Walk Link along X or Y toward `target` using real D-pad inputs."""
        addr = ADDR["LINK_X"] if axis == "x" else ADDR["LINK_Y"]
        pos_btn = "Right" if axis == "x" else "Down"
        neg_btn = "Left" if axis == "x" else "Up"
        for _ in range(max_steps):
            if stop_pred is not None and stop_pred():
                return True
            cur_val = self.cur.u16(addr)
            delta = target - cur_val
            if abs(delta) <= tol:
                return True
            btn = pos_btn if delta > 0 else neg_btn
            frames = step_frames if abs(delta) >= 10 else max(1, min(step_frames, abs(delta) // 2 or 1))
            self.cur.step(frames, btn)
        return abs(self.cur.u16(addr) - target) <= tol + 2

    def step_onto_warp(self, x_tile8: int, y_tile8: int, direction: str, room_id: int, dest_room: int) -> bool:
        """Align X within $07:D11A warp tolerance (X&0x0F < 4) and step across warp tile (x_tile8*8, y_tile8*8)."""
        rx = (room_id & 0x0F) << 9
        target_x = rx + x_tile8 * 8
        for _ in range(110):
            if self.room() == dest_room:
                self.cur._until(lambda: self.room() == dest_room and self.cur.u8(ADDR["SUB"]) == 0, 240, 4)
                return self.room() == dest_room and self.cur.u8(ADDR["SUB"]) == 0
            cur_x = self.xy()[0]
            if abs(cur_x - target_x) > 2:
                self.walk_to_axis("x", target_x, tol=1, max_steps=60, stop_pred=lambda: self.room() == dest_room)
            else:
                self.cur.step(2, direction)
        return self.room() == dest_room and self.cur.u8(ADDR["SUB"]) == 0

    def walk_until(
        self,
        direction: str,
        pred: Callable[[], bool],
        *,
        max_steps: int = 90,
        step_frames: int = 6,
    ) -> bool:
        for _ in range(max_steps):
            if pred():
                return True
            self.cur.step(step_frames, direction)
        return bool(pred())

    def position_in_room_quadrant(
        self,
        room_id: int,
        qx: int,
        qy: int,
        rel_x: int,
        rel_y: int,
        *,
        prev_room: int | None = None,
    ) -> None:
        """Load `room_id` if needed and frame camera/scroll squarely on quadrant (qx, qy)."""
        rt = self.cur
        rx = (room_id & 0x0F) << 9
        ry = (room_id >> 4) << 9
        if self.room() != room_id or rt.u8(ADDR["MODULE"]) != 0x07:
            rt._pause()
            if prev_room is not None:
                rt.w8(ADDR["PREV_ROOM"], prev_room & 0xFF)
            rt.w8(ADDR["ROOM"], room_id & 0xFF)
            rt.w8(ADDR["ROOM"] + 1, (room_id >> 8) & 0xFF)
            rt.w8(ADDR["SUB"], 0x07)
            rt.w8(ADDR["SUBSUB"], 0x00)
            rt._until(lambda: self.room() == room_id and rt.u8(ADDR["SUB"]) == 0, 240, 4)
        bx = rx + (0x100 if qx else 0)
        by = ry + (0x110 if qy else 0)
        rt._pause()
        rt.w8(ADDR["QUADRANT"], qx & 1)
        rt.w8(ADDR["QUADRANT"] + 1, qy & 1)
        for addr in (0x7E00E0, 0x7E00E2):
            rt.w8(addr, bx & 0xFF); rt.w8(addr + 1, bx >> 8)
        for addr in (0x7E00E6, 0x7E00E8):
            rt.w8(addr, by & 0xFF); rt.w8(addr + 1, by >> 8)
        # Keep East/West bounds on quadrant X, full N..S span so doorway scrolls work
        for addr, val in (
            (0x7E0600, ry), (0x7E0602, ry), (0x7E0604, ry + 0x110), (0x7E0606, ry + 0x110),
            (0x7E0608, bx), (0x7E060A, bx), (0x7E060C, bx), (0x7E060E, bx),
            (ADDR["LINK_X"], rx + rel_x), (ADDR["LINK_Y"], ry + rel_y),
        ):
            rt.w8(addr, val & 0xFF); rt.w8(addr + 1, val >> 8)
        rt.step(8)

    def enter_overworld_0b_at(self, x: int, y: int) -> None:
        """Transition into Light World Area $0B (Kalyxo Castle) and stand Link at (x, y)."""
        rt = self.cur
        if rt.u8(ADDR["INDOORS"]) != 0 or rt.u8(ADDR["AREA"]) != 0x0B:
            rt.load_overworld(0x0059, 0x0B)
        rt._pause()
        rt.w8(ADDR["LINK_X"], x & 0xFF)
        rt.w8(ADDR["LINK_X"] + 1, (x >> 8) & 0xFF)
        rt.w8(ADDR["LINK_Y"], y & 0xFF)
        rt.w8(ADDR["LINK_Y"] + 1, (y >> 8) & 0xFF)
        rt.step(6)

    def wait_msg(self, msg_id: int | None = None, max_frames: int = 420) -> int:
        rt = self.cur
        rt._until(
            lambda: (rt.u8(ADDR["MSG_SUB"]) != 0 or rt.u8(ADDR["MODULE"]) == 0x0E)
            and (msg_id is None or rt.u16(ADDR["MESSAGE"]) == msg_id),
            max_frames,
            4,
        )
        prev_pos = -1
        stable = 0
        for _ in range(55):
            if rt.u8(ADDR["MSG_SUB"]) == 0 and rt.u8(ADDR["MODULE"]) != 0x0E:
                break
            subsub = rt.u8(0x7E1CD4)
            cur_pos = rt.u16(0x7E1CD9)
            if subsub >= 3:
                if cur_pos == prev_pos:
                    stable += 1
                    if stable >= 3:
                        break
                else:
                    stable = 0
                    prev_pos = cur_pos
            rt.step(4)
        if rt.u8(ADDR["MSG_SUB"]) != 0 or rt.u8(ADDR["MODULE"]) == 0x0E:
            rt.step(4)
        return rt.u16(ADDR["MESSAGE"])

    def dismiss_msg(self) -> None:
        self.cur.close_message(dismiss_followups=True)

    def equip_stone_mask(self, *, on: bool) -> None:
        """Toggle Stone Mask (BoundMask=5) via real R button input after knockback/idle settles."""
        rt = self.cur
        rt._until(lambda: rt.u8(ADDR["LINK_STATE"]) == 0, 120, 4)
        want = bool(on)
        for _ in range(3):
            cur_on = rt.u8(ADDR["CLOAK"]) != 0
            if cur_on == want:
                return
            rt.tap("R", 6, 18)
            rt._until(lambda: (rt.u8(ADDR["CLOAK"]) != 0) == want, 60, 4)
        require((rt.u8(ADDR["CLOAK"]) != 0) == want, f"Stone Mask ($55) failed to reach {want} on R press")

    def reclaim_blade_at_plinth(self) -> None:
        """Walk to the $54 BL blade table south front (X=$0878, Y=$0B90; 1b96cd568) and press A."""
        rt = self.cur
        for _ in range(10):
            if rt.u8(ADDR["SWORD"]) == 2:
                return
            rt._until(lambda: rt.u8(ADDR["LINK_STATE"]) == 0 and rt.u8(0x7E004D) == 0, 90, 4)
            self.walk_to_axis("y", 0x0BB0, tol=2, max_steps=60)  # clear the table, approach from the south
            self.walk_to_axis("x", 0x0878, tol=2, max_steps=60)
            self.walk_to_axis("y", 0x0B90, tol=2, max_steps=60)
            rt.tap("Up", 2, 2)
            rt.tap("A", 6, 12)
            if rt.u8(ADDR["SWORD"]) == 2:
                return
        require(rt.u8(ADDR["SWORD"]) == 2, f"Expected Sword=2 after $54 plinth reclaim, got {rt.u8(ADDR['SWORD'])}")

    def cold_save_quit_and_relaunch(self, tag: str) -> bytes:
        """Save & Quit via controller, persist .srm bytes to disk, cold-reopen fresh process."""
        rt = self.cur
        rt.save_and_quit()
        srm_blob = rt.read_sram()
        require(len(srm_blob) == srm_mod.SRM_SIZE, f"Expected 8192-byte SRAM, got {len(srm_blob)}")
        saved_srm = self.work / f"{tag}.srm"
        saved_srm.write_bytes(srm_blob)
        self.close_session()
        rt2 = self.open_session(f"{tag}_reopen", srm_path=saved_srm)
        rt2.open_file_select()
        rt2.reload_file(choice=0)
        return srm_blob


def run_loop1(w: D3WalkthroughRuntime) -> None:
    """Loop 1: Castle Flow ($59->$49->$48->$49, $39 gate blocked, $56->$57, pre-escape gates)."""
    rt = w.cur
    # 1a. Enter $59 via Ent $2B -> walk up carpet -> enter BR -> Warp (54,53) -> $49
    rt.enter_entrance(0x002B, 0x0059)
    require(w.room() == 0x59, f"Expected $59 on Ent $2B, got ${w.room():02X}")
    w.snap("01_59_flow.png")

    # Room 0x59 origin: X=(9*512)=$1200, Y=(5*512)=$0A00. Walk N up carpet into TL, back S, E across BR carpet
    # (y=ry59+380 skips Pit (41,52)) to x=rx59+432 (tile 54, &0x0F==0), then step S onto 0xFCA Warp (54,53) -> $49
    rx59 = (0x59 & 0x0F) << 9
    ry59 = (0x59 >> 4) << 9
    require(w.walk_to_axis("y", ry59 + 0xB8, max_steps=100), f"$59 carpet N walk stalled xy={w.xy()}")
    w.walk_to_axis("y", ry59 + 380, max_steps=90)
    entered_49 = w.step_onto_warp(54, 53, "Down", 0x59, 0x49)
    require(entered_49, f"$59 BR Warp failed to reach $49 (room=${w.room():02X}, xy={w.xy()})")
    w.record("loop1_59_to_49")

    # 1b. Test $48 TR stepped Z-bridge -> $49 (clear of West 37..42, Top 7..11, Bottom-right 50..57 pits)
    rx48 = (0x48 & 0x0F) << 9
    ry48 = (0x48 >> 4) << 9
    w.position_in_room_quadrant(0x48, 1, 0, 372, 192, prev_room=0x49)
    w.walk_to_axis("y", ry48 + 120, max_steps=40, stop_pred=lambda: w.room() == 0x49)
    crossed_48_to_49 = w.walk_until("Right", lambda: w.room() == 0x49 and rt.u8(ADDR["SUB"]) == 0, max_steps=80)
    require(crossed_48_to_49, f"$48 TR Z-bridge failed to cross to $49 (room=${w.room():02X}, xy={w.xy()})")
    w.record("loop1_48_bridge_to_49")

    # 1c. Test $39 lightning gate blocks BOTH normal and Stone Mask Link pre-escape
    rx39 = (0x39 & 0x0F) << 9
    ry39 = (0x39 >> 4) << 9
    w.position_in_room_quadrant(0x39, 1, 1, 296, 384, prev_room=0x49)
    w.walk_to_axis("x", rx39 + 376, max_steps=50)
    w.walk_until("Up", lambda: w.room() == 0x29 or w.xy()[1] <= ry39 + 300, max_steps=40)
    require(w.room() == 0x39 and w.xy()[1] >= ry39 + 320,
            f"Pre-escape $39 barrier let normal Link pass! room=${w.room():02X}, xy={w.xy()}")
    w.equip_stone_mask(on=True)
    w.walk_until("Up", lambda: w.room() == 0x29 or w.xy()[1] <= ry39 + 300, max_steps=30)
    require(w.room() == 0x39 and w.xy()[1] >= ry39 + 320,
            f"Pre-escape $39 barrier let Stone Mask Link pass! room=${w.room():02X}, xy={w.xy()}")
    w.snap("02_39_gate_blocked.png")
    w.equip_stone_mask(on=False)
    w.record("loop1_39_blocked")

    # 1d. $56 TR East aisle (center carpet x=rx56+372, y=ry56+132 clears (54,14) tall torch) reaches $57
    rt.enter_entrance(0x0028, 0x0056)
    rx56 = (0x56 & 0x0F) << 9
    ry56 = (0x56 >> 4) << 9
    w.position_in_room_quadrant(0x56, 1, 1, 372, 384)
    w.walk_to_axis("y", ry56 + 132, max_steps=100)
    w.walk_to_axis("x", rx56 + 452, max_steps=60, stop_pred=lambda: w.room() == 0x57)
    w.walk_to_axis("y", ry56 + 120, max_steps=30, stop_pred=lambda: w.room() == 0x57)
    reached_57 = w.walk_until("Right", lambda: w.room() == 0x57 and rt.u8(ADDR["SUB"]) == 0, max_steps=70)
    require(reached_57, f"$56 TR East aisle failed to reach $57 (room=${w.room():02X}, xy={w.xy()})")
    w.record("loop1_56_to_57")

    # 1e. Outdoor Ent $32 blocked pre-escape + $80<->$55 warp blocked pre-escape
    w.enter_overworld_0b_at(0x0980, 0x0228)  # front step of Kalyxo Castle Prison Entrance $32
    entered_32_pre = w.walk_until("Up", lambda: rt.u8(ADDR["INDOORS"]) == 1, max_steps=25)
    require(not entered_32_pre, "Outdoor Ent $32 admitted Link pre-escape!")
    # Also verify $80 warp (42, 8) stays blocked in $80 pre-escape
    rt.enter_entrance(0x002A, 0x0058)  # load underworld engine cleanly, then position in $80 TR
    w.position_in_room_quadrant(0x80, 1, 0, 42 * 8, 14 * 8, prev_room=0x70)
    w.walk_until("Up", lambda: w.room() == 0x55, max_steps=40, step_frames=2)
    require(w.room() == 0x80, "$80 -> $55 warp admitted Link pre-escape!")
    w.record("loop1_pre_escape_gates_ok")


def run_loop2(w: D3WalkthroughRuntime) -> None:
    """Loop 2: $56 chest $FB1 -> Farore -> SW hall arrest -> $1CC -> $65 cell & Thief $1CF."""
    rt = w.cur
    rt.enter_entrance(0x0028, 0x0056)
    rx56 = (0x56 & 0x0F) << 9
    ry56 = (0x56 >> 4) << 9
    # Walk north up BL carpet from Ent $28 through the Big Key Door to TL chest $FB1 (14,15) and open with [A]
    w.walk_to_axis("x", rx56 + 120, max_steps=40)
    w.walk_to_axis("y", ry56 + 138, max_steps=120)
    for _ in range(4):
        if rt.u8(ADDR["MSG_SUB"]) != 0 or (rt.u8(ADDR["AMBUSH_FLAGS"]) & AMBUSH_PENDING):
            break
        rt.tap("Up", 2, 2)
        rt.tap("A", 6, 12)
        rt.step(6, "Up")
    w.wait_msg(max_frames=360)
    w.dismiss_msg()
    require(
        rt.u8(ADDR["AMBUSH_FLAGS"]) & AMBUSH_PENDING,
        f"Expected CastleAmbush Pending bit after $FB1 chest, got ${rt.u8(ADDR['AMBUSH_FLAGS']):02X}",
    )
    require(w.room() == 0x56, "Link should remain in $56 after Farore dismissal")

    # Walk south from TL chest into $56 SW hall arrest zone ($0C20..$0CE0, $0B20..$0BE0), then let guards march in.
    # The $56 octagon south exit can snag Link at y=$0AB8 on current builds; nudge X until he clears y=$0AE0.
    for nx in (0x0C78, 0x0C7C, 0x0C74, 0x0C7A, 0x0C76, 0x0C80, 0x0C70, 0x0C78):
        if rt.u8(ADDR["MSG_SUB"]) != 0 or w.xy()[1] > 0x0AE0:
            break
        w.walk_to_axis("x", nx, tol=1, max_steps=20, stop_pred=lambda: rt.u8(ADDR["MSG_SUB"]) != 0)
        if w.walk_until("Down", lambda: rt.u8(ADDR["MSG_SUB"]) != 0 or w.xy()[1] > 0x0AE0, max_steps=15):
            break
    require(
        rt.u8(ADDR["MSG_SUB"]) != 0 or w.xy()[1] > 0x0AE0,
        f"Link snagged leaving $56 TL octagon south exit at {w.xy()}",
    )
    w.walk_to_axis("x", 0x0C78, max_steps=40, stop_pred=lambda: rt.u8(ADDR["MSG_SUB"]) != 0)
    w.walk_to_axis("y", 0x0B50, max_steps=90, stop_pred=lambda: rt.u8(ADDR["MSG_SUB"]) != 0)
    msg = w.wait_msg(0x01CC, max_frames=360)
    require(msg == 0x01CC, f"Expected $1CC taunt box in $56 SW hall, got ${msg:04X}")
    w.snap("03_56_taunt_1cc.png")
    w.dismiss_msg()

    # Mirror fade lands in $65 (X=$0AD0, Y=$0D18), Sword 2->0, flags=$21
    rt._until(
        lambda: w.room() == 0x65 and rt.u8(ADDR["MODULE"]) == 0x07 and rt.u8(ADDR["SUB"]) == 0,
        600,
        8,
    )
    lx, ly = w.xy()
    require(w.room() == 0x65, f"Expected landing in $65, got ${w.room():02X}")
    require(abs(lx - 0x0AD0) <= 16 and abs(ly - 0x0D18) <= 16, f"Unexpected $65 spawn ({lx:#06x},{ly:#06x})")
    require(rt.u8(ADDR["SWORD"]) == 0, f"Expected Sword=0 after capture, got {rt.u8(ADDR['SWORD'])}")
    require(
        rt.u8(ADDR["AMBUSH_FLAGS"]) == 0x21,
        f"Expected CastleAmbushFlags=$21, got ${rt.u8(ADDR['AMBUSH_FLAGS']):02X}",
    )
    w.record("loop2_captured_in_65")

    # Keyblock refuses in $65 (row 46 col 35 -> rx65+280, ry65+360); talk [A] to $C4 Thief -> $1CF hint displays & dismisses
    rx65 = (0x65 & 0x0F) << 9
    ry65 = (0x65 >> 4) << 9
    keys_before = rt.u8(ADDR["KEYS"])
    w.walk_to_axis("x", rx65 + 280, max_steps=40)
    w.walk_to_axis("y", ry65 + 356, max_steps=40)
    rt.step(12, "Down")
    require(rt.u8(ADDR["KEYS"]) == keys_before, "$65 keyblock must not consume a key while sealed")
    require(w.xy()[1] <= ry65 + 372, "$65 keyblock let Link pass while sealed")
    if rt.u8(ADDR["MSG_SUB"]) != 0 or rt.u8(ADDR["MODULE"]) == 0x0E:
        w.dismiss_msg()

    thief = [s for s in w.sprites() if s["kind"] == 0xC4]
    require(bool(thief), f"Expected Thief ($C4) active in $65, found {w.sprites()}")
    tx, ty = thief[0]["x"], thief[0]["y"]
    # Walk North at x=rx65+280 to ry65+260 (clears keyblock corridor & stays above (45,34)/(46,36) pad),
    # then East into Thief alcove (x=tx=$0B60), then North with fine 2-frame steps to ty+21 ($0CF5, inside $0CF0..$0CF8)
    # without touching Thief contact hitbox (< $0CF0).
    w.walk_to_axis("y", ry65 + 260, tol=2, max_steps=60)
    w.walk_to_axis("x", tx, tol=1, max_steps=60)
    w.walk_to_axis("y", ty + 21, tol=2, max_steps=30, step_frames=2)
    rt.tap("Up", 1, 2)
    rt.step(2)
    rt.tap("A", 4, 12)
    hint_msg = w.wait_msg(0x01CF, max_frames=240)
    require(
        hint_msg == 0x01CF,
        f"Expected Thief $1CF hint message, got ${hint_msg:04X} "
        f"(xy={w.xy()}, thief=({tx},{ty}), dir={rt.u8(0x7E002F)}, "
        f"link_state={rt.u8(ADDR['LINK_STATE'])}, mask={rt.u8(ADDR['MASK'])}, msg_sub={rt.u8(ADDR['MSG_SUB'])})",
    )
    w.snap("04_65_cell_thief_1cf.png")
    w.dismiss_msg()
    w.record("loop2_thief_hint_ok")


def crawl_65_to_64(w: D3WalkthroughRuntime, *, check_moosh: bool) -> None:
    """Shrink at $65 pad (46..47, 36..37), optionally verify Moosh blocked, crawl Minish maze to $64."""
    rt = w.cur
    rx65 = (0x65 & 0x0F) << 9
    ry65 = (0x65 >> 4) << 9

    # Walk to $65 shrink pad (46..47, 36..37 -> +372, +292) until Minish ($02B2=5)
    w.walk_to_axis("x", rx65 + 372, max_steps=60, stop_pred=lambda: rt.u8(ADDR["MASK"]) == 5)
    w.walk_to_axis("y", ry65 + 292, max_steps=60, stop_pred=lambda: rt.u8(ADDR["MASK"]) == 5)
    rt._until(lambda: rt.u8(ADDR["MASK"]) == 5, 120, 4)
    require(rt.u8(ADDR["MASK"]) == 5, f"Expected Minish form (5) on $65 shrink pad, got {rt.u8(ADDR['MASK'])}")

    # Position at cell Minish wall hole mouth (x=28..29, y=30.5 -> +224, +244)
    w.walk_to_axis("y", ry65 + 244, tol=1, max_steps=50, step_frames=4)
    w.walk_to_axis("x", rx65 + 224, tol=1, max_steps=60, step_frames=4)

    if check_moosh:
        rt._pause()
        rt.w8(ADDR["MASK"], 7)
        rt.step(4)
        rt.step(24, "Up")
        require(w.room() == 0x65 and w.xy()[1] >= ry65 + 220,
                f"Moosh ($02B2=7) entered $65 Minish crack! xy={w.xy()}")
        rt._pause()
        rt.w8(ADDR["MASK"], 5)
        rt.step(4)

    # Exact $65 16px Minish tunnel waypoints (Y = row*8 - 7 to center Link's Y+8..Y+22 probe; X = col*8) -> West door (2,47) -> $64
    waypoints = (
        ("y", ry65 + 169),
        ("x", rx65 + 288),
        ("y", ry65 + 105),
        ("x", rx65 + 352),
        ("y", ry65 + 41),
        ("x", rx65 + 80),
        ("y", ry65 + 105),
        ("x", rx65 + 144),
        ("y", ry65 + 169),
        ("x", rx65 + 64),
        ("y", ry65 + 280),
        ("y", ry65 + 372),
    )
    for axis, target in waypoints:
        w.walk_to_axis(axis, target, tol=1, max_steps=140, step_frames=4)

    crossed = w.walk_until("Left", lambda: w.room() == 0x64 and rt.u8(ADDR["SUB"]) == 0, max_steps=160, step_frames=2)
    require(crossed, f"Minish Link failed to exit $65 West door into $64 (room=${w.room():02X}, xy={w.xy()})")


def sneak_64_and_reclaim_54(w: D3WalkthroughRuntime) -> None:
    """Navigate $64 stealthily past both patrols -> North door (14,4) -> $54 SW grow pad -> reclaim blade."""
    rt = w.cur
    rx64 = (0x64 & 0x0F) << 9
    ry64 = (0x64 >> 4) << 9

    def wait_patrol_clear(subtype: int, lane_x: int) -> None:
        prev_x: int | None = None
        for _ in range(220):
            ps = [s for s in w.sprites() if s["kind"] == 0x41 and s["subtype"] == subtype]
            if not ps:
                return
            cur_x = ps[0]["x"]
            # Wait until patrol is to the right of lane_x AND walking right (back turned to Link)
            if prev_x is not None and cur_x >= lane_x + 48 and cur_x > prev_x:
                return
            prev_x = cur_x
            rt.step(4)

    # Stay safely in the $64 East doorway (>= $09D0) until Lower Patrol (0xE4) moves west (< rx64+336),
    # then clear the doorway jamb (x=+440) and immediately duck South below $0D78 to y=+408.
    for _ in range(220):
        ps = [s for s in w.sprites() if s["kind"] == 0x41 and s["subtype"] == 0xE4]
        if not ps or ps[0]["x"] < rx64 + 336:
            break
        rt.step(4)
    w.walk_to_axis("x", rx64 + 440, tol=2, max_steps=30, stop_pred=lambda: w.room() == 0x54)
    w.walk_to_axis("y", ry64 + 408, tol=2, max_steps=40, stop_pred=lambda: w.room() == 0x54)
    w.walk_to_axis("x", rx64 + 248, tol=2, max_steps=110, stop_pred=lambda: w.room() == 0x54)
    wait_patrol_clear(0xE4, rx64 + 248)
    w.walk_to_axis("y", ry64 + 184, tol=2, max_steps=110, stop_pred=lambda: w.room() == 0x54)
    # Move West along y=+184 (well below Upper Patrol $0C80) to North door lane x=+116, wait for patrol walking East, enter $54
    w.walk_to_axis("x", rx64 + 116, tol=2, max_steps=80, stop_pred=lambda: w.room() == 0x54)
    wait_patrol_clear(0xE3, rx64 + 116)
    entered_54 = w.walk_until("Up", lambda: w.room() == 0x54 and rt.u8(ADDR["SUB"]) == 0, max_steps=120)
    require(entered_54, f"Failed to reach $54 from $64 (room=${w.room():02X}, xy={w.xy()})")

    # Grow at $54 SW pad (X=$0878, Y=$0B80) -> walk North to plinth (X=$0880, Y=$0A80) -> reclaim via [A]
    w.walk_to_axis("x", 0x0878, max_steps=60)
    w.walk_to_axis("y", 0x0B80, max_steps=60)
    rt._until(lambda: rt.u8(ADDR["MASK"]) == 0, 120, 4)
    require(rt.u8(ADDR["MASK"]) == 0, f"Expected normal Link (0) after $54 SW grow pad, got {rt.u8(ADDR['MASK'])}")

    w.reclaim_blade_at_plinth()
    require(rt.u8(ADDR["AMBUSH_FLAGS"]) == 0x29, f"Expected flags=$29 after reclaim, got ${rt.u8(ADDR['AMBUSH_FLAGS']):02X}")


def run_loop3(w: D3WalkthroughRuntime) -> None:
    """Loop 3: Shrink $65 -> Moosh blocked -> $64 patrol catch -> retry -> $54 reclaim -> Save&Quit reopen."""
    rt = w.cur
    crawl_65_to_64(w, check_moosh=True)
    require(w.room() == 0x64 and rt.u8(ADDR["MASK"]) == 5, "Expected Minish Link inside $64")
    rx64 = (0x64 & 0x0F) << 9
    ry64 = (0x64 >> 4) << 9
    for _ in range(220):
        ps = [s for s in w.sprites() if s["kind"] == 0x41 and s["subtype"] == 0xE4]
        if not ps or ps[0]["x"] < rx64 + 336 or w.room() != 0x64:
            break
        rt.step(4)
    w.walk_to_axis("x", rx64 + 440, tol=2, max_steps=30, stop_pred=lambda: w.room() == 0x65 or rt.u8(ADDR["SUB"]) != 0)
    w.walk_to_axis("y", ry64 + 408, max_steps=40, stop_pred=lambda: w.room() == 0x65 or rt.u8(ADDR["SUB"]) != 0)
    w.walk_to_axis("x", rx64 + 320, max_steps=60, stop_pred=lambda: w.room() == 0x65 or rt.u8(ADDR["SUB"]) != 0)
    for _ in range(70):
        if w.room() != 0x64 or rt.u8(ADDR["SUB"]) != 0:
            break
        ps = [s for s in w.sprites() if s["kind"] == 0x41 and s["subtype"] == 0xE4]
        if ps and abs(ps[0]["x"] - w.xy()[0]) <= 72:
            break
        rt.step(4)
    if w.room() == 0x64 and rt.u8(ADDR["SUB"]) == 0:
        w.snap("05_64_patrol_tables.png")

    # Get caught by a patrol in $64 -> native fade reset back to $65 unarmed (Sword=0, flags=$21)
    for _ in range(5):
        if w.room() == 0x65 or rt.u8(ADDR["SUB"]) != 0 or rt.u8(ADDR["MSG_SUB"]) != 0:
            break
        cur_patrols = [s for s in w.sprites() if s["kind"] in (0x41, 0x42, 0xC4, 0x6B)]
        if not cur_patrols:
            break
        cx, cy = w.xy()
        closest = sorted(cur_patrols, key=lambda s: abs(s["y"] - cy) + abs(s["x"] - cx))[0]
        w.walk_to_axis("x", closest["x"], max_steps=45, stop_pred=lambda: w.room() == 0x65 or rt.u8(ADDR["SUB"]) != 0)
        w.walk_to_axis("y", closest["y"], max_steps=45, stop_pred=lambda: w.room() == 0x65 or rt.u8(ADDR["SUB"]) != 0)
    # The catch shows the $1CC taunt before the fade; close it so the reset can run.
    for _ in range(6):
        if w.room() == 0x65 and rt.u8(ADDR["MODULE"]) == 0x07 and rt.u8(ADDR["SUB"]) == 0:
            break
        if rt.u8(ADDR["MSG_SUB"]) != 0 or rt.u8(ADDR["MODULE"]) == 0x0E:
            w.dismiss_msg()
        rt._until(
            lambda: (w.room() == 0x65 and rt.u8(ADDR["MODULE"]) == 0x07 and rt.u8(ADDR["SUB"]) == 0)
            or rt.u8(ADDR["MSG_SUB"]) != 0,
            120,
            8,
        )
    require(w.room() == 0x65, f"Expected patrol catch to return Link to $65, got ${w.room():02X}")
    require(rt.u8(ADDR["SWORD"]) == 0 and rt.u8(ADDR["AMBUSH_FLAGS"]) == 0x21, "Unarmed checkpoint state mismatch after catch")
    w.record("loop3_caught_reset_65")

    # Retry & sneak past patrols in $64 into $54 -> grow at SW pad -> reclaim blade at $54 plinth
    crawl_65_to_64(w, check_moosh=False)
    sneak_64_and_reclaim_54(w)
    w.snap("06_54_reclaim_blade.png")
    w.record("loop3_reclaim_in_54")

    # Save&Quit BEFORE leaving $55 + cold disk-SRAM reopen -> wakes unarmed in $65 (Sword=0, flags=$21) and Thief back!
    w.cold_save_quit_and_relaunch("loop3_unarmed_reopen")
    rt2 = w.cur
    require(w.room() == 0x65, f"Cold reopen before escape landed in ${w.room():02X}, expected $65")
    require(rt2.u8(ADDR["SWORD"]) == 0, f"Cold reopen must clear Sword (got {rt2.u8(ADDR['SWORD'])})")
    require(rt2.u8(ADDR["AMBUSH_FLAGS"]) == 0x21, f"Cold reopen must restore flags=$21, got ${rt2.u8(ADDR['AMBUSH_FLAGS']):02X}")
    thief2 = [s for s in w.sprites() if s["kind"] == 0xC4]
    require(bool(thief2), "Thief ($C4) must reappear on cold reopen before leaving $55!")
    w.record("loop3_cold_reopen_ok")


def run_loop4(w: D3WalkthroughRuntime) -> None:
    """Loop 4: Complete $65->$64->$54 reclaim->$55->outdoors, $1D1 once, Ent $32/$80, & $39->$29."""
    rt = w.cur
    crawl_65_to_64(w, check_moosh=False)
    sneak_64_and_reclaim_54(w)

    # Walk from $54 plinth to East doorway (rx54+176, ry54+116 -> East into $55), re-aligning Y if a Rat/Rope bumps Link
    rx54 = (0x54 & 0x0F) << 9
    ry54 = (0x54 >> 4) << 9
    # The blade table is in the BL chamber (1b96cd568): go north through the BL/TL door lane first.
    w.walk_to_axis("x", rx54 + 0x78, tol=2, max_steps=40)
    w.walk_to_axis("y", ry54 + 116, tol=2, max_steps=120)
    w.walk_to_axis("x", rx54 + 176, tol=2, max_steps=40)
    entered_55 = False
    for _ in range(90):
        if w.room() == 0x55 and rt.u8(ADDR["SUB"]) == 0:
            entered_55 = True
            break
        if w.room() == 0x54 and rt.u8(ADDR["LINK_STATE"]) == 0 and rt.u8(0x7E004D) == 0:
            cur_x, cur_y = w.xy()
            if abs(cur_y - (ry54 + 116)) > 6:
                if cur_x > rx54 + 188:
                    w.walk_to_axis("x", rx54 + 176, tol=2, max_steps=20, stop_pred=lambda: w.room() == 0x55)
                w.walk_to_axis("y", ry54 + 116, tol=2, max_steps=30, stop_pred=lambda: w.room() == 0x55)
        rt.step(6, "Right")
    if not entered_55:
        entered_55 = w.room() == 0x55 and rt.u8(ADDR["SUB"]) == 0
    require(entered_55, f"$54 -> $55 transition failed (room=${w.room():02X}, xy={w.xy()})")

    # In $55 NW->NE->SE->SW: dodge col-6 pillar (x=44->y=90->x=88->y=50), clear table to NE stairs (x=288->y=90->x=296->y=160->x=120), exit South
    rx55 = (0x55 & 0x0F) << 9
    ry55 = (0x55 >> 4) << 9
    w.walk_to_axis("x", rx55 + 44, tol=2, max_steps=40)
    w.walk_to_axis("y", ry55 + 90, tol=2, max_steps=40)
    w.walk_to_axis("x", rx55 + 88, tol=2, max_steps=40)
    w.walk_to_axis("y", ry55 + 50, tol=2, max_steps=40)
    w.walk_to_axis("x", rx55 + 288, tol=2, max_steps=110)
    w.walk_to_axis("y", ry55 + 90, tol=2, max_steps=40)
    w.walk_to_axis("x", rx55 + 296, tol=2, max_steps=30)
    w.walk_to_axis("y", ry55 + 160, tol=2, max_steps=70)
    w.walk_to_axis("x", rx55 + 120, tol=2, max_steps=120)
    exited_ow = w.walk_until(
        "Down",
        lambda: rt.u8(ADDR["INDOORS"]) == 0 and rt.u8(ADDR["MODULE"]) == 0x09,
        max_steps=180,
    )
    require(exited_ow, f"Failed to exit $55 south outdoors (room=${w.room():02X}, mod={w.module()}, xy={w.xy()})")
    nat_x, nat_y = w.xy()

    # Verify $1D1 notice appears once, CastleAmbushFlags=$2B, SpawnPoint=Sanctuary
    notice = w.wait_msg(0x01D1, max_frames=300)
    require(notice == 0x01D1, f"Expected $1D1 escape notice outdoors, got ${notice:04X}")
    w.snap("07_0b_escape_1d1.png")
    w.dismiss_msg()
    require(rt.u8(ADDR["AMBUSH_FLAGS"]) == 0x2B, f"Expected flags=$2B post-escape, got ${rt.u8(ADDR['AMBUSH_FLAGS']):02X}")
    require(rt.u8(ADDR["SPAWN_POINT"]) == SPAWN_SANCTUARY, f"Expected SpawnPoint=Sanctuary ($01), got ${rt.u8(ADDR['SPAWN_POINT']):02X}")
    w.record("loop4_escaped_1d1_once", nat_x=f"0x{nat_x:04X}", nat_y=f"0x{nat_y:04X}")

    # Save&Quit + cold reopen -> verify $1D1 does NOT repeat!
    w.cold_save_quit_and_relaunch("loop4_escaped_reopen")
    rt2 = w.cur
    rt2.step(30)
    require(
        rt2.u8(ADDR["MSG_SUB"]) == 0 and rt2.u16(ADDR["MESSAGE"]) != 0x01D1,
        "$1D1 notice repeated after Save&Quit + cold reopen!",
    )
    require(rt2.u8(ADDR["AMBUSH_FLAGS"]) == 0x2B, "Post-escape flags=$2B did not persist across cold reopen")

    # Verify Ent $32 and $80<->$55 warp pads work post-escape (load OW $0B via $55 so camera aligns at Ent $32)
    rt2.load_overworld(0x0055, 0x0B)
    rt2.step(12)
    require(
        w.walk_until(
            "Up",
            lambda: w.room() == 0x55 and rt2.u8(ADDR["MODULE"]) == 0x07 and rt2.u8(ADDR["SUB"]) == 0,
            max_steps=80,
        ),
        f"Outdoor Ent $32 remained blocked post-escape! mod={w.module()}, xy={w.xy()}",
    )
    # Walk from $55 arrival (120,467) -> N through y=37..26 passage (y=160) ->
    # East to stairs (296) -> N up stairs (y=90) -> East around pillar (340,76) -> NE warp (44,8) -> $80
    rx55 = (0x55 & 0x0F) << 9
    ry55 = (0x55 >> 4) << 9
    w.walk_to_axis("x", rx55 + 120, tol=2, max_steps=40)
    w.walk_to_axis("y", ry55 + 160, tol=2, max_steps=160)
    w.walk_to_axis("x", rx55 + 296, tol=2, max_steps=110)
    w.walk_to_axis("y", ry55 + 90, tol=2, max_steps=80)
    w.walk_to_axis("x", rx55 + 340, tol=2, max_steps=40)
    w.walk_to_axis("y", ry55 + 76, tol=2, max_steps=40)
    require(w.step_onto_warp(44, 8, "Up", 0x55, 0x80),
            f"$55 -> $80 warp pad failed post-escape! room=${w.room():02X}, xy={w.xy()}")
    # In $80, warp (42, 8) sits immediately next to landing (44, 8); align X to 42*8 and step onto (42, 8)
    rx80 = (0x80 & 0x0F) << 9
    ry80 = (0x80 >> 4) << 9
    w.walk_to_axis("y", ry80 + 96, max_steps=30)
    require(w.step_onto_warp(42, 8, "Up", 0x80, 0x55),
            f"$80 -> $55 warp pad failed post-escape! room=${w.room():02X}, xy={w.xy()}")
    w.record("loop4_wing_gates_unlocked")

    # Verify $39 lightning gate admits Link from BR past ElectricBarrier -> TR -> Big Key Door -> $29 post-escape
    rx39 = (0x39 & 0x0F) << 9
    ry39 = (0x39 >> 4) << 9
    w.position_in_room_quadrant(0x39, 1, 1, 296, 384, prev_room=0x49)
    w.walk_to_axis("x", rx39 + 376, max_steps=50)
    passed_barrier = w.walk_until("Up", lambda: w.xy()[1] <= ry39 + 332 or w.room() == 0x29, max_steps=60)
    require(passed_barrier, f"Post-escape $39 barrier blocked Link at {w.xy()}")
    w.snap("08_39_gate_open.png")
    admitted = w.walk_until("Up", lambda: w.room() == 0x29 and rt2.u8(ADDR["SUB"]) == 0, max_steps=160)
    require(admitted, f"Post-escape $39 gate failed to admit Link into $29 (room=${w.room():02X}, xy={w.xy()})")
    w.record("loop4_39_gate_open")


def expected_shots(*, include_legacy_castle_flow: bool = False) -> tuple[str, ...]:
    loop1_shots = set() if include_legacy_castle_flow else {"01_59_flow.png", "02_39_gate_blocked.png"}
    return tuple(name for name, _ in SHOT_NAMES if name not in loop1_shots)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", type=Path, default=DEFAULT_ROM)
    ap.add_argument("--sym", type=Path, default=DEFAULT_SYM)
    ap.add_argument("--work", type=Path, default=DEFAULT_WORK)
    ap.add_argument("--proof-dir", type=Path, default=DEFAULT_PROOF_DIR)
    ap.add_argument("--brain-dir", type=Path, default=DEFAULT_BRAIN_DIR,
                    help="Optional secondary directory to mirror proof screenshots into")
    ap.add_argument("--deadline", type=float, default=900.0)
    ap.add_argument("--include-legacy-castle-flow", action="store_true",
                    help="Also run legacy loop 1 (pre-rework $59/$48/$49 Wave-5 castle layout, dropped 2026-11-24)")
    ap.add_argument("--skip-castle-flow", action="store_true",
                    help="Backwards-compatible alias (loop 1 is already skipped by default on current ROMs)")
    ap.add_argument("--dry-run", action="store_true", help="Validate seed SRM, safe paths, and plan without launching Mesen2")
    args = ap.parse_args(argv)

    run_legacy_loop1 = bool(args.include_legacy_castle_flow and not args.skip_castle_flow)
    req_shots = expected_shots(include_legacy_castle_flow=run_legacy_loop1)

    assert_safe_path(args.rom)
    assert_safe_path(args.work)
    assert_safe_path(args.proof_dir)

    seed_srm = build_d3_seed_srm(args.work / "d3_walkthrough_seed.srm")
    syms = parse_sym_file(args.sym)

    if args.dry_run:
        print(json.dumps({
            "mode": "dry-run",
            "rom": str(args.rom),
            "rom_exists": args.rom.is_file(),
            "sym": str(args.sym),
            "sym_count": len(syms),
            "seed_srm": str(seed_srm),
            "seed_bytes": seed_srm.stat().st_size,
            "include_legacy_castle_flow": run_legacy_loop1,
            "screenshots": list(req_shots),
            "mesen2_oos_root": os.environ.get("MESEN2_OOS_ROOT", ""),
        }, indent=2))
        return 0

    if not args.rom.is_file():
        raise FileNotFoundError(f"Candidate ROM not found: {args.rom}")

    with D3WalkthroughRuntime(
        rom=args.rom,
        work=args.work,
        seed_srm=seed_srm,
        brain_dir=args.brain_dir,
        proof_dir=args.proof_dir,
        deadline=args.deadline,
    ) as w:
        rt = w.open_session("main_walkthrough", srm_path=seed_srm)
        rt.boot()
        if run_legacy_loop1:
            run_loop1(w)
        run_loop2(w)
        run_loop3(w)
        run_loop4(w)

        missing_shots = [name for name in req_shots if name not in w.captures]
        require(not missing_shots, f"Missing proof screenshots: {missing_shots}")

        report = {
            "passed": True,
            "rom": str(args.rom),
            "captures": w.captures,
            "events": w.log_events,
        }
        report_path = args.work / "walkthrough_report.json"
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"passed": True, "report": str(report_path), "shots": len(w.captures)}))
    return 0


class TestD3PrisonMesenHarness(unittest.TestCase):
    """Offline sanity checks for the D3 prison Mesen walkthrough harness."""

    def test_safe_path_blocks_protected_targets(self) -> None:
        for bad in (
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            REPO / "Roms/oos168x.sfc",
            REPO / "DevBuilds/Latest.sfc",
            Path("/tmp/oos-rc-play/save.srm"),
        ):
            with self.assertRaises(ValueError, msg=f"Should reject {bad}"):
                assert_safe_path(bad)

    def test_default_skips_dropped_wave5_loop1_and_has_no_hardcoded_brain_dir(self) -> None:
        self.assertIsNone(DEFAULT_BRAIN_DIR)
        self.assertNotIn("20261124", str(SCRATCH_ROOT))
        default_shots = expected_shots(include_legacy_castle_flow=False)
        self.assertEqual(len(default_shots), 6)
        self.assertNotIn("01_59_flow.png", default_shots)
        self.assertIn("03_56_taunt_1cc.png", default_shots)
        self.assertIn("08_39_gate_open.png", default_shots)
        legacy_shots = expected_shots(include_legacy_castle_flow=True)
        self.assertEqual(len(legacy_shots), 8)

    def test_dry_run_generates_valid_d3_seed_srm(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-d3-harness-test-") as td:
            work = Path(td) / "work"
            proof = Path(td) / "proof"
            fake_rom = Path(td) / "candidate.sfc"
            buf = io.StringIO()
            old_stdout = sys.stdout
            try:
                sys.stdout = buf
                rc = main([
                    "--dry-run",
                    "--rom", str(fake_rom),
                    "--sym", str(Path(td) / "candidate.sym"),
                    "--work", str(work),
                    "--proof-dir", str(proof),
                ])
            finally:
                sys.stdout = old_stdout
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["mode"], "dry-run")
            self.assertFalse(payload["include_legacy_castle_flow"])
            self.assertEqual(payload["seed_bytes"], srm_mod.SRM_SIZE)
            self.assertEqual(len(payload["screenshots"]), 6)
            srm_data = Path(payload["seed_srm"]).read_bytes()
            self.assertEqual(len(srm_data), srm_mod.SRM_SIZE)
            self.assertEqual(srm_data[ADDR["SWORD"] - 0x7EF000], 0x02)
            self.assertEqual(srm_data[ADDR["AMBUSH_FLAGS"] - 0x7EF000], 0x00)
            self.assertEqual(srm_data[ADDR["SPAWN_POINT"] - 0x7EF000], SPAWN_SANCTUARY)


if __name__ == "__main__":
    raise SystemExit(main())
