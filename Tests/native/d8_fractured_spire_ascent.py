#!/usr/bin/env python3
"""Headless owned Mesen2-OOS T2/T3 verification for D8 Fractured Spire.

Exercises:
  1. Part A (T2): Boot -> D8 entrance $29 -> $90 (Farore 4-dir follow + shadow) ->
     $91 (polished Beamos alive, L-swap to Playable Farore, step onto $24 plate,
     L-swap back latches D8Farore_HoldActive & $0642 & opens $91 East shutter $0468,
     Link touch-release clears HoldActive) -> multi-tier room loads ($92, $93-$95,
     $A0 polished enemies + Farore, $A7 Farore follows, $B0 solo vault + polished
     enemies + L-swap blocked, $A6 Farore wait anchor $0C38/$1440, $96 Boss $C3 +
     L-swap blocked).
  2. Part B (T3): sky_eighth_essence.py `sky` ceremony (7-orbit -> 8th-drop -> flash
     + restore -> Farore beside Link + 1 placeholder line $013B -> exit to $87)
     -> in-game Save & Quit -> cold Mesen2 restart -> `verify_reopened` SRAM proof ->
     `owned` & `legacy-owned` control checks.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[2]
NATIVE_DIR = Path(__file__).resolve().parent
MESEN_OOS_ROOT = Path(os.environ.get("MESEN2_OOS_ROOT") or Path.home() / "src/hobby/mesen2-oos")
CLIENT_LIB_ROOT = MESEN_OOS_ROOT / "tools" / "oos_client"

for p in (str(REPO / "Scripts/Agents"), str(NATIVE_DIR), str(CLIENT_LIB_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from mesen2_client_lib.bridge import MesenBridge  # noqa: E402
from native_session import NativeSession  # noqa: E402
import sky_eighth_essence as essence  # noqa: E402

M = dict(
    module=0x7E0010, sub=0x7E0011, indoors=0x7E001B, bright=0x7E0013, frame=0x7E001A,
    room=0x7E00A0, prev_room=0x7E00A2, quadrant=0x7E00A9, area=0x7E008A, subsub=0x7E00B0,
    dungeon=0x7E040C, entrance=0x7E010E, cont=0x7E010A, respawn=0x7E04AA, hdma=0x7E009B,
    world=0x7EF3CA, world_flag=0x7E0FFF, follower=0x7EF3CC, link_x=0x7E0022, link_y=0x7E0020,
    link_gfx=0x7E00BC, current_mask=0x7E02B2, link_dir=0x7E002F, link_floor=0x7E00EE,
    shutter=0x7E0468, switch_flag=0x7E0642, choice=0x7E1CE8,
    hold_active=0x7F5F92, hold_grace=0x7F5F93, ring_phase=0x7F5F97,
    spr_xl=0x7E0D10, spr_xh=0x7E0D30, spr_yl=0x7E0D00, spr_yh=0x7E0D20,
    spr_misc_b=0x7E0DB0, spr_state=0x7E0DD0, spr_type=0x7E0E20, spr_subtype=0x7E0E30,
)


def require(ok: bool, msg: str) -> None:
    if not ok:
        raise RuntimeError(msg)


class _SessionProxy:
    def __init__(self, active: "ActiveBridge"):
        self._active = active

    def pause(self) -> None:
        self._active._pause()


class ActiveBridge:
    """Adapter matching Tests/native/sky_eighth_essence.py `.b/.step/.session/.snap`."""

    def __init__(self, socket: Path, pid: int, job_dir: Path, snaps_dir: Path):
        self.socket = socket
        self.pid = pid
        self.job = job_dir
        self.snaps_dir = snaps_dir
        self.snaps_dir.mkdir(parents=True, exist_ok=True)
        self.b = MesenBridge(str(socket))
        self.session = _SessionProxy(self)
        self._snap_idx = 0
        self.snaps: list[dict] = []

    def _paused(self) -> bool:
        reply = self.b.send_command("STATE")
        data = reply.get("data", {}) if reply.get("success") else {}
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except json.JSONDecodeError:
                return False
        return bool(data.get("paused"))

    def _pause(self, timeout: float = 8.0) -> None:
        if self._paused():
            return
        self.b.pause()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self._paused():
                return
            time.sleep(0.01)
        raise RuntimeError("Mesen2 did not pause")

    def _frames(self) -> int:
        value = self.b.get_rom_info().get("frameCount", 0)
        return int(value, 0) if isinstance(value, str) else int(value)

    def wait_ready(self, timeout: float = 35.0) -> None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.socket.exists() and self.b.ensure_connected(retries=1, delay=0.1):
                res = self.b.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"})
                if res.get("success") and self.b.get_cpu_state():
                    self._pause()
                    return
            time.sleep(0.25)
        raise RuntimeError(f"Mesen socket not ready within {timeout}s: {self.socket}")

    def step(self, count: int = 1, buttons: str = "") -> None:
        self._pause()
        res = self.b.send_command("INPUT", {"buttons": buttons, "frames": "0", "player": "0"})
        require(bool(res.get("success")), f"INPUT rejected: {res}")
        before = self._frames()
        res = self.b.send_command("FRAME", {"count": str(count)})
        require(bool(res.get("success")), f"FRAME rejected: {res}")
        end = time.monotonic() + max(8.0, count / 6.0)
        while time.monotonic() < end:
            if self._frames() >= before + count and self._paused():
                break
            time.sleep(0.005)
        else:
            raise RuntimeError(f"FRAME({count}) timed out at {self._frames()} (from {before})")
        if buttons:
            self.b.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"})

    def tap(self, button: str, hold: int = 4, settle: int = 8) -> None:
        self.step(2)
        self.step(hold, button)
        self.step(settle)

    def snap(self, label: str) -> str:
        self._pause()
        png = self.b.screenshot()
        require(bool(png), f"SCREENSHOT failed for {label}")
        self._snap_idx += 1
        out = self.snaps_dir / f"{self._snap_idx:02d}_{label}.png"
        out.write_bytes(png)
        self.snaps.append({"index": self._snap_idx, "label": label, "path": str(out)})
        return str(out)

    def r(self, addr: int) -> int:
        return self.b.read_memory(addr) & 0xFF

    def w16(self, addr: int) -> int:
        return self.b.read_memory16(addr) & 0xFFFF

    def wb(self, addr: int, val: int) -> None:
        require(self.b.write_memory(addr, val & 0xFF), f"write_memory ${addr:06X} rejected")

    def ww(self, addr: int, val: int) -> None:
        require(self.b.write_memory16(addr, val & 0xFFFF), f"write_memory16 ${addr:06X} rejected")

    def poke(self, pairs: list[tuple[int, int]]) -> None:
        self._pause()
        for addr, val in pairs:
            self.wb(addr, val)

    def poke16(self, pairs: list[tuple[int, int]]) -> None:
        self._pause()
        for addr, val in pairs:
            self.ww(addr, val)

    def state(self) -> dict:
        return {
            "module": self.r(M["module"]),
            "sub": self.r(M["sub"]),
            "room": self.w16(M["room"]),
            "area": self.r(M["area"]),
            "indoors": self.r(M["indoors"]),
            "bright": self.r(M["bright"]),
            "dungeon": self.r(M["dungeon"]),
            "lx": self.w16(M["link_x"]),
            "ly": self.w16(M["link_y"]),
            "shutter": self.r(M["shutter"]),
            "switch": self.r(M["switch_flag"]),
            "hold": self.r(M["hold_active"]),
            "mask": self.r(M["current_mask"]),
            "gfx": self.r(M["link_gfx"]),
            "crystals": self.r(0x7EF37A),
        }

    def sprites(self) -> list[dict]:
        st = self.b.read_block(M["spr_state"], 16)
        ty = self.b.read_block(M["spr_type"], 16)
        sub = self.b.read_block(M["spr_subtype"], 16)
        mb = self.b.read_block(M["spr_misc_b"], 16)
        xl = self.b.read_block(M["spr_xl"], 16)
        xh = self.b.read_block(M["spr_xh"], 16)
        yl = self.b.read_block(M["spr_yl"], 16)
        yh = self.b.read_block(M["spr_yh"], 16)
        out = []
        for i in range(16):
            if st[i]:
                out.append({
                    "slot": i,
                    "state": st[i],
                    "type": ty[i],
                    "subtype": sub[i],
                    "misc_b": mb[i],
                    "x": xl[i] | (xh[i] << 8),
                    "y": yl[i] | (yh[i] << 8),
                })
        return out

    def farore_actor(self) -> dict | None:
        for sp in self.sprites():
            if sp["type"] == 0x73 and sp["subtype"] == 0xD8 and sp["state"] == 0x09:
                return sp
        return None


def boot_to_playable(act: ActiveBridge) -> dict:
    for _ in range(120):
        s = act.state()
        if s["module"] in (0x07, 0x09) and s["sub"] == 0 and s["bright"] == 0x0F:
            act.step(8)
            return act.state()
        if s["module"] == 0x01:
            act.tap("A", 4, 8)
        elif s["module"] == 0x00:
            act.tap("Start", 4, 12)
        else:
            act.step(12)
    raise RuntimeError(f"Timed out booting to playable: {act.state()}")


def wait_playable(act: ActiveBridge, *, indoors: int | None = None, room: int | None = None,
                  max_steps: int = 120) -> dict:
    for _ in range(max_steps):
        s = act.state()
        ok = s["module"] in (0x07, 0x09) and s["sub"] == 0 and s["bright"] == 0x0F
        if indoors is not None:
            ok = ok and s["indoors"] == indoors
        if room is not None:
            ok = ok and s["room"] == room
        if ok:
            return s
        act.step(8)
    raise RuntimeError(f"Timed out awaiting playable (indoors={indoors}, room={room}): {act.state()}")


def steer_to(act: ActiveBridge, tx: int, ty: int, *, tol: int = 2, max_steps: int = 80,
             stop_fn=None) -> tuple[int, int]:
    """Steer Link/Playable-Farore with closed-loop D-pad steps toward world (tx, ty)."""
    lx, ly = act.w16(M["link_x"]), act.w16(M["link_y"])
    prev = (lx, ly)
    prefer_y = False
    for _ in range(max_steps):
        if stop_fn is not None and stop_fn():
            return lx, ly
        dx, dy = tx - lx, ty - ly
        if abs(dx) <= tol and abs(dy) <= tol:
            return lx, ly
        if (abs(dx) > tol and not prefer_y) or abs(dy) <= tol:
            btn = "Right" if dx > 0 else "Left"
            dist = abs(dx)
        else:
            btn = "Down" if dy > 0 else "Up"
            dist = abs(dy)
        act.step(1 if dist <= 4 else 2, btn)
        nx, ny = act.w16(M["link_x"]), act.w16(M["link_y"])
        if (nx, ny) == prev and abs(dx) > tol and abs(dy) > tol:
            prefer_y = not prefer_y
        else:
            prefer_y = False
        prev = (nx, ny)
        lx, ly = nx, ny
    return lx, ly


def enter_dungeon(act: ActiveBridge, entrance: int, expected_room: int, *, clear_d8_crystal: bool = True) -> dict:
    act.poke([
        (0x7EF000 + expected_room * 2, 0), (0x7EF000 + expected_room * 2 + 1, 0),
        (0x7EF000 + 0x96 * 2, 0), (0x7EF000 + 0x96 * 2 + 1, 0),
        (0x7EF000 + 0x91 * 2, 0), (0x7EF000 + 0x91 * 2 + 1, 0),
        (0x7EF580 + 0x91 * 2, 0), (0x7EF580 + 0x91 * 2 + 1, 0),
        (M["follower"], 0), (M["world"], 0), (M["world_flag"], 0),
        (M["current_mask"], 0), (M["link_gfx"], 0x10),
        (M["entrance"], entrance), (M["entrance"] + 1, 0),
        (M["cont"], 1), (M["respawn"], 0), (M["indoors"], 1),
        (M["sub"], 0), (M["subsub"], 0), (M["module"], 0x05),
    ])
    if clear_d8_crystal:
        act.poke([(0x7EF37A, 0)])
    s = wait_playable(act, indoors=1, room=expected_room)
    act.step(16)
    return act.state()


def load_room_quadrant(act: ActiveBridge, room: int, local_x: int = 0x78, local_y: int = 0x78,
                       qx: int = 0, qy: int = 0, facing: int = 0) -> dict:
    bx = (room & 0x0F) << 9
    by = (room & 0xF0) << 5
    cx = bx + (qx << 8)
    cy = by + (qy << 8)
    act.poke16([
        (M["link_x"], bx + local_x), (M["link_y"], by + local_y),
        (0x7E0600, cy), (0x7E0602, cy), (0x7E0604, cy + 0x10), (0x7E0606, cy + 0x10),
        (0x7E0608, cx), (0x7E060A, cx), (0x7E060C, cx), (0x7E060E, cx),
        (0x7E00E0, cx), (0x7E00E2, cx), (0x7E00E6, cy), (0x7E00E8, cy),
    ])
    act.poke([
        (0x7E00A9, qx),
        (0x7E00AA, qy),
        (M["link_dir"], facing),
        (M["prev_room"], room & 0xFF),
        (M["room"], room & 0xFF),
        (M["room"] + 1, room >> 8),
        (M["sub"], 0x15),
        (M["subsub"], 0),
    ])
    wait_playable(act, indoors=1, room=room, max_steps=200)
    act.poke16([
        (M["link_x"], bx + local_x), (M["link_y"], by + local_y),
        (0x7E0600, cy), (0x7E0602, cy), (0x7E0604, cy + 0x10), (0x7E0606, cy + 0x10),
        (0x7E0608, cx), (0x7E060A, cx), (0x7E060C, cx), (0x7E060E, cx),
        (0x7E00E0, cx), (0x7E00E2, cx), (0x7E00E6, cy), (0x7E00E8, cy),
    ])
    act.poke([(0x7E00A9, qx), (0x7E00AA, qy), (M["link_dir"], facing)])
    face_btn = {0: "Up", 2: "Down", 4: "Left", 6: "Right"}[facing]
    act.step(2, face_btn)
    act.step(60)
    wait_playable(act, indoors=1, room=room)
    act.step(12)
    return act.state()


def save_and_quit_to_sram(act: ActiveBridge) -> bytes:
    act.tap("Select", 16, 16)
    for _ in range(6):
        if act.r(M["choice"]) == 1 or act.r(M["module"]) in (0x00, 0x17):
            break
        act.tap("Down", 6, 8)
    if act.r(M["module"]) not in (0x00, 0x17):
        act.tap("A", 6, 24)
    if act.r(M["module"]) not in (0x00, 0x01):
        act.poke([(M["sub"], 0), (M["module"], 0x17)])
    for _ in range(180):
        s = act.state()
        if (s["module"], s["sub"]) == (0x00, 0x08) or (s["module"] == 0x01 and s["sub"] >= 0x05):
            break
        act.step(8)
    act.step(8)
    sram = bytes(act.b.read_block(0, 8192, "SnesSaveRam"))
    require(len(sram) == 8192, f"Expected 8192 SRAM bytes, got {len(sram)}")
    return sram


def stop_pid(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    for _ in range(40):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def run_t2_ascent(act: ActiveBridge) -> dict:
    rep: dict = {"checks": []}

    def record(name: str, ok: bool, detail: object) -> None:
        rep["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
        require(ok, f"T2 check '{name}' failed: {detail}")

    # 1. Enter $29 -> $90 (Fractured Spire 1F Foyer)
    # Entrance $29 places Link in the South doorway (local_y=$1D8) where behind-Link
    # candidates are off-room; walk Link North past local_y<=416 so Farore joins cleanly.
    enter_dungeon(act, 0x29, 0x0090, clear_d8_crystal=True)
    act.step(75, "Up")
    act.step(8)
    s90 = act.state()
    f90 = act.farore_actor()
    record("90_entry_farore_staged", s90["dungeon"] == 0x04 and f90 is not None and f90["misc_b"] == 1,
           {"state": s90, "farore": f90})

    # Walk in 4 directions to exercise 4-dir follow + shadow without blackout
    start_f = (f90["x"], f90["y"])
    for btn in ("Right", "Up", "Left", "Down"):
        act.step(30, btn)
    s90_after = act.state()
    f90_after = act.farore_actor()
    act.snap("t2_90_farore_follow")
    moved = f90_after is not None and (abs(f90_after["x"] - start_f[0]) + abs(f90_after["y"] - start_f[1])) > 0
    record("90_farore_follows_4dir", s90_after["module"] == 7 and s90_after["bright"] == 0x0F and moved,
           {"start": start_f, "end": f90_after, "state": s90_after})

    # 2. Walk Link naturally through $90's East door into $91 SW, then East into SE.
    # Preserves clean room palette filter ($7EC540==$7EC340) & Farore SP-6 (aux[03]).
    FARORE_AUX03 = [0x7FFF, 0x237E, 0x1175, 0x369E, 0x14A5, 0x1B71, 0x1E60]

    def cgram_snapshot() -> dict:
        return {
            "bg2_bak": [act.w16(0x7EC340 + i * 2) for i in range(4)],
            "bg2_liv": [act.w16(0x7EC540 + i * 2) for i in range(4)],
            "sp6_liv": [act.w16(0x7EC6C2 + i * 2) for i in range(7)],
        }

    bx90, by90 = (0x90 & 0x0F) << 9, (0x90 & 0xF0) << 5
    steer_to(act, bx90 + 440, by90 + 376, tol=4, max_steps=160)
    for _ in range(15):
        act.step(16, "Right")
        if act.w16(M["room"]) == 0x0091:
            break
    wait_playable(act, indoors=1, room=0x0091)

    bx91, by91 = (0x91 & 0x0F) << 9, (0x91 & 0xF0) << 5
    steer_to(act, bx91 + 368, by91 + 376, tol=4, max_steps=240)
    if act.r(M["sub"]) != 0:
        wait_playable(act, indoors=1, room=0x0091)
    steer_to(act, bx91 + 368, by91 + 384, tol=4, max_steps=160)
    act.step(30)
    s91 = act.state()
    f91 = act.farore_actor()
    cg91 = cgram_snapshot()
    record("91_se_shutter_closed",
           s91["room"] == 0x91 and f91 is not None and f91["misc_b"] == 1 and s91["shutter"] == 1
           and cg91["bg2_liv"] == cg91["bg2_bak"] and cg91["sp6_liv"] == FARORE_AUX03,
           {"farore": f91, "shutter": s91["shutter"], "cgram": cg91})

    # L-swap into Playable Farore ($0A / bank $61), wait 32f so transform cloud clears, snap proof
    act.tap("L", 4, 32)
    s_pf = act.state()
    act.snap("t2_91_playable_farore")
    record("91_lswap_to_playable_farore", s_pf["mask"] == 0x0A and s_pf["gfx"] == 0x61, s_pf)

    # Steer Playable Farore onto SE pressure plate (bx+416, by+412 -> feet 424,426 inside (416..431, 424..439))
    plate_target_x = bx91 + 416
    plate_target_y = by91 + 412
    end_pf = steer_to(act, plate_target_x, plate_target_y, tol=2, max_steps=80)
    # Press L to swap back to Link and settle 32f so AddTransformationCloud clears cleanly
    act.tap("L", 4, 32)
    s_hold = act.state()
    f_hold = act.farore_actor()
    cg_hold = cgram_snapshot()
    act.snap("t2_91_hold_shutter_open")
    record("91_hold_opens_tag24_shutter",
           s_hold["mask"] == 0x00 and s_hold["hold"] == 1 and s_hold["switch"] == 1
           and s_hold["shutter"] == 0 and f_hold is not None
           and cg_hold["bg2_liv"] == cg_hold["bg2_bak"] and cg_hold["sp6_liv"] == FARORE_AUX03,
           {"state": s_hold, "farore": f_hold, "pf_end": end_pf, "cgram": cg_hold})

    # Steer Link onto anchored Farore (<14px) to verify touch-release clears HoldActive
    steer_to(act, f_hold["x"], f_hold["y"], tol=2, max_steps=80,
             stop_fn=lambda: act.r(M["hold_active"]) == 0)
    s_rel = act.state()
    record("91_touch_release_clears_hold", s_rel["hold"] == 0, s_rel)

    # Verify relocated NW Beamos + clean Module07_15_WarpPad CGRAM in $91 NW
    s91_nw = load_room_quadrant(act, 0x91, local_x=168, local_y=152, qx=0, qy=0, facing=6)
    beamos = [sp for sp in act.sprites() if sp["type"] == 0x61]
    f91_nw = act.farore_actor()
    cg91_nw = cgram_snapshot()
    act.snap("t2_91_beamos_start")
    record("91_beamos_nw_loaded",
           s91_nw["room"] == 0x91 and len(beamos) >= 1 and f91_nw is not None and f91_nw["misc_b"] == 1
           and cg91_nw["bg2_liv"] == cg91_nw["bg2_bak"] and cg91_nw["sp6_liv"] == FARORE_AUX03,
           {"beamos": beamos, "farore": f91_nw, "cgram": cg91_nw})

    # 3. Remaining ascent rooms across 1F ($92), B1 ($93-$95), B2 ($A0, $A7, $B0), B3 ($A6, $96)
    for rid, lx, ly, qx, qy, fc in (
        (0x92, 128, 128, 0, 0, 0),
        (0x93, 384, 360, 1, 1, 0),
        (0x94, 128, 128, 0, 0, 0),
        (0x95, 184, 112, 0, 0, 0),
    ):
        sr = load_room_quadrant(act, rid, local_x=lx, local_y=ly, qx=qx, qy=qy, facing=fc)
        fr = act.farore_actor()
        record(f"{rid:02X}_follow_and_no_blackout",
               sr["room"] == rid and sr["bright"] == 0x0F and fr is not None and fr["misc_b"] == 1,
               {"state": sr, "farore": fr})

    # $A0 (B2 Bridge Hub): SW open floor next to Wizzrobe $9B (96, 352) + Farore follows
    sA0 = load_room_quadrant(act, 0xA0, local_x=136, local_y=368, qx=0, qy=1, facing=0)
    spA0 = act.sprites()
    enemiesA0 = [sp for sp in spA0 if sp["type"] in (0x9B, 0xA7)]
    fA0 = act.farore_actor()
    act.snap("t2_A0_enemies_farore")
    record("A0_polished_enemies_and_farore",
           sA0["room"] == 0xA0 and len(enemiesA0) >= 1 and fA0 is not None and fA0["misc_b"] == 1,
           {"enemies": enemiesA0, "farore": fA0})

    # $A7 (B2 North Hub): SW wide-open bottom hall (NW is pit!); Farore follows
    sA7 = load_room_quadrant(act, 0xA7, local_x=144, local_y=384, qx=0, qy=1, facing=0)
    fA7 = act.farore_actor()
    record("A7_farore_follow_present", sA7["room"] == 0xA7 and fA7 is not None and fA7["misc_b"] == 1,
           {"state": sA7, "farore": fA7})

    # $B0 (B2 Solo Vault): NW open floor next to Stalfos $A7 (112, 96); Farore absent, L-swap blocked
    sB0 = load_room_quadrant(act, 0xB0, local_x=120, local_y=120, qx=0, qy=0, facing=0)
    spB0 = act.sprites()
    enemiesB0 = [sp for sp in spB0 if sp["type"] in (0x9B, 0xA7)]
    fB0 = act.farore_actor()
    act.tap("L", 4, 16)
    sB0_after = act.state()
    act.snap("t2_B0_vault_solo")
    record("B0_solo_vault_enemies_no_farore_no_lswap",
           sB0["room"] == 0xB0 and len(enemiesB0) >= 1 and fB0 is None and sB0_after["mask"] == 0,
           {"enemies": enemiesB0, "farore": fB0, "after_L": sB0_after})

    # $A6 (B3 Ante): Farore waits anchored at NW ($0C38, $1440) even as Link walks East
    sA6 = load_room_quadrant(act, 0xA6, local_x=0x78, local_y=0x70, qx=0, qy=0, facing=0)
    act.step(20, "Right")
    fA6 = act.farore_actor()
    act.snap("t2_A6_farore_wait")
    record("A6_farore_anchored_nw",
           fA6 is not None and fA6["misc_b"] == 1 and (fA6["x"], fA6["y"]) == (0x0C38, 0x1440),
           {"farore": fA6, "state": act.state()})

    # $96 (B3 Boss Spire): SW boss arena; Boss $C3 active, Farore absent, L-swap blocked
    s96 = load_room_quadrant(act, 0x96, local_x=120, local_y=392, qx=0, qy=1, facing=0)
    sp96 = act.sprites()
    boss96 = [sp for sp in sp96 if sp["type"] == 0xC3]
    f96 = act.farore_actor()
    act.tap("L", 4, 16)
    s96_after = act.state()
    act.snap("t2_96_boss_loaded")
    record("96_boss_c3_solo_no_lswap",
           s96["room"] == 0x96 and len(boss96) >= 1 and f96 is None and s96_after["mask"] == 0,
           {"boss": boss96, "farore": f96, "after_L": s96_after})

    rep["passed"] = True
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", required=True, type=Path)
    ap.add_argument("--sym", required=True, type=Path)
    ap.add_argument("--seed", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)

    run_dir = args.out.resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    snaps_dir = run_dir / "snaps"
    snaps_dir.mkdir(parents=True, exist_ok=True)

    rom_copy = run_dir / "candidate.sfc"
    sym_copy = run_dir / "candidatex.sym"
    shutil.copy2(args.rom, rom_copy)
    shutil.copy2(args.sym, sym_copy)

    home1 = run_dir / "home1"
    home2 = run_dir / "home2"
    (home1 / "Saves").mkdir(parents=True, exist_ok=True)
    (home2 / "Saves").mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.seed, home1 / "Saves" / "candidate.srm")

    summary: dict = {"passed": False, "snaps": []}

    with NativeSession("agy-d8-fractured-spire", "d8-t2-t3-ascent-and-essence", run_dir, deadline=480, lane="mesen") as sess:
        # --- Session 1: T2 Ascent + T3 8th Essence + Owned Control + Save & Quit ---
        pid1, sock1 = sess.launch_mesen(rom_copy, home=home1)
        act1 = ActiveBridge(sock1, pid1, run_dir, snaps_dir)
        act1.wait_ready()
        boot_to_playable(act1)

        summary["t2_ascent"] = run_t2_ascent(act1)

        # Clean $96 admission: clear tags ($00AE/$00AF) before zeroing sprites so kill-room tag $0A
        # does not trigger door-open submode [7, 5], then let any boss contact recoil settle.
        def prepare_clean_96(act: ActiveBridge) -> None:
            load_room_quadrant(act, 0x96, local_x=120, local_y=400, qx=0, qy=1, facing=0)
            act.poke([(0x7E00AE, 0), (0x7E00AF, 0), (0x7E0403, 0)] + [(M["spr_state"] + i, 0) for i in range(16)])
            for _ in range(30):
                act.step(4)
                s = act.state()
                if s["module"] == 0x07 and s["sub"] == 0 and act.r(0x7E005D) == 0 and act.r(0x7E004D) == 0:
                    break
            wait_playable(act, indoors=1, room=0x96)

        prepare_clean_96(act1)
        sky_res = essence.run(act1, run_dir / "t3_sky.json", case="sky")
        summary["t3_sky"] = sky_res
        require(sky_res.get("passed"), f"T3 sky failed: {sky_res}")

        # In-game Save & Quit from OW exit -> extract cartridge SRAM for Session 2 cold reopen
        sram_blob = save_and_quit_to_sram(act1)
        (home2 / "Saves" / "candidate.srm").write_bytes(sram_blob)

        # Boot saved slot back to playable, re-enter D8 -> $96 and D1 -> $4A for negative controls
        boot_to_playable(act1)
        enter_dungeon(act1, 0x29, 0x0090, clear_d8_crystal=False)
        prepare_clean_96(act1)
        owned_res = essence.run(act1, run_dir / "t3_owned.json", case="owned")
        summary["t3_owned"] = owned_res
        require(owned_res.get("passed"), f"T3 owned control failed: {owned_res}")

        enter_dungeon(act1, 0x26, 0x004A, clear_d8_crystal=False)
        act1.poke([(0x7E00AE, 0), (0x7E00AF, 0), (0x7E0403, 0)] + [(M["spr_state"] + i, 0) for i in range(16)])
        act1.step(4)
        wait_playable(act1, indoors=1, room=0x004A)
        legacy_res = essence.run(act1, run_dir / "t3_legacy_owned.json", case="legacy-owned")
        summary["t3_legacy_owned"] = legacy_res
        require(legacy_res.get("passed"), f"T3 legacy-owned control failed: {legacy_res}")

        summary["snaps"].extend(act1.snaps)
        stop_pid(pid1)

        # --- Session 2: Fresh Cold Boot Reopen Verification ---
        pid2, sock2 = sess.launch_mesen(rom_copy, home=home2)
        act2 = ActiveBridge(sock2, pid2, run_dir, snaps_dir)
        act2.wait_ready()
        boot_to_playable(act2)
        reopen_res = essence.verify_reopened(act2, run_dir / "t3_reopen.json", sky_res["expected_reopen"])
        summary["t3_reopen"] = reopen_res
        act2.snap("t3_cold_reopen_ok")
        require(reopen_res.get("passed"), f"T3 cold reopen failed: {reopen_res}")

        # Open Pause Menu -> cycle R until Quest screen ($0200 == 6, MenuScrollLevelH == 0)
        # to prove all 8/8 Essences (Crystals == $FF) render lit in the Quest Essence Ring.
        act2.tap("Start", 4, 24)
        for _ in range(40):
            if act2.r(M["module"]) == 0x0E and act2.r(0x7E0200) in (4, 6):
                break
            act2.step(4)
        require(act2.r(M["module"]) == 0x0E, f"Pause menu failed to open: {act2.state()}")
        for _ in range(5):
            if act2.r(0x7E0200) == 6 and act2.r(0x7E1E71) == 0:
                break
            act2.tap("R", 4, 36)
            for _ in range(30):
                if act2.r(0x7E0200) in (4, 6):
                    break
                act2.step(4)
        require(act2.r(0x7E0200) == 6 and act2.r(0x7E1E71) == 0,
                f"Quest screen not reached: mode={act2.r(M['module']):02X} state={act2.r(0x7E0200)} page={act2.r(0x7E1E71)}")
        act2.step(8)
        act2.snap("t3_quest_screen_8_essences")
        summary["quest_screen_crystals"] = act2.r(0x7EF37A)
        require(summary["quest_screen_crystals"] == 0xFF,
                f"Expected Crystals=$FF on Quest screen, got {summary['quest_screen_crystals']:#02x}")

        summary["snaps"].extend(act2.snaps)
        stop_pid(pid2)

    summary["passed"] = True
    out_json = run_dir / "d8_t2_t3_summary.json"
    out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": True, "t2_checks": len(summary["t2_ascent"]["checks"]),
                      "ring_phases": sky_res.get("observed_ring_phases"),
                      "msg_boxes": sky_res.get("msg_boxes"),
                      "exit_area": sky_res.get("expected_exit_area"),
                      "snaps": len(summary["snaps"]), "summary": str(out_json)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
