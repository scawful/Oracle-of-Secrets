#!/usr/bin/env python3
"""T2 native headless Mesen2-OOS verification for SPR-02.

ROM table checks + Room $00C9 Guru-Guru ($B2) / spriteset $22 proof.
Companion Lakesnes/unit tests cover Dark Link Prep, Urchin poof window,
Dog priority, and Portal/Whirlpool property contracts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[2]
AFS = Path.home() / ".context/projects/oracle-of-secrets"
DEFAULT_SEED = AFS / "scratchpad/handoffs/boss_art_workflow_2026-10-22/d8_native_2026-11-03/rl52/fixture.srm"
AFS_OUT = AFS / "scratchpad/auto_runs/20261125T142526Z/SPR-02/native"

sys.path.insert(0, str(REPO / "Scripts/Agents"))
sys.path.insert(0, "/Users/scawful/src/hobby/mesen2-oos/tools/oos_client")
os.environ.setdefault("MESEN2_OOS_ROOT", "/Users/scawful/src/hobby/mesen2-oos")

from native_session import NativeSession  # noqa: E402
from mesen2_client_lib.bridge import MesenBridge  # noqa: E402

SPR_STATE = 0x7E0DD0
SPR_TYPE = 0x7E0E20
MOD = 0x7E0010
SUB = 0x7E0011
BRIGHT = 0x7E0013
INDOORS = 0x7E001B
ROOM = 0x7E00A0
AA3 = 0x7E0AA3
OAM = 0x7E0800
# Entrance $33 lands Shrine of Wisdom / Abyss Windmill Room $00C9.
ENTRANCE_00C9 = 0x33


def pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def sym_addr(sym_text: str, name: str) -> int:
    m = re.search(rf"^([0-9A-Fa-f]{{2}}):([0-9A-Fa-f]{{4}})\s+(?:Oracle_)?{re.escape(name)}\s*$", sym_text, re.M)
    if not m:
        raise RuntimeError(f"Missing symbol: {name}")
    return int(m[1] + m[2], 16)


def is_paused(b: MesenBridge) -> bool:
    reply = b.send_command("STATE")
    if not reply.get("success"):
        return False
    state = reply.get("data", {})
    if isinstance(state, str):
        state = json.loads(state)
    return state.get("paused") is True


def pause_wait(b: MesenBridge, timeout: float = 5.0) -> None:
    if is_paused(b):
        return
    b.pause()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if is_paused(b):
            return
        time.sleep(0.01)
    raise RuntimeError("Timed out waiting for Mesen pause")


def frame_count(b: MesenBridge) -> int:
    val = b.get_rom_info().get("frameCount", 0)
    return int(val, 0) if isinstance(val, str) else int(val)


def step_frames(b: MesenBridge, count: int = 1, buttons: str = "") -> None:
    pause_wait(b)
    assert b.send_command("INPUT", {"buttons": buttons, "frames": "0", "player": "0"}).get("success")
    before = frame_count(b)
    assert b.send_command("FRAME", {"count": str(count)}).get("success")
    end = time.monotonic() + max(5.0, count / 10.0)
    while time.monotonic() < end:
        if frame_count(b) >= before + count and is_paused(b):
            break
        time.sleep(0.005)
    else:
        raise RuntimeError(f"FRAME({count}) timed out")
    if buttons:
        b.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"})


def tap_button(b: MesenBridge, button: str, hold: int = 4, settle: int = 12) -> None:
    step_frames(b, 2, "")
    step_frames(b, hold, button)
    step_frames(b, settle, "")


def wait_until_boot_state(b: MesenBridge, pred, max_frames: int, step: int, label: str) -> None:
    spent = 0
    while spent < max_frames:
        if pred(b.read_memory(MOD), b.read_memory(SUB)):
            return
        chunk = min(step, max_frames - spent)
        step_frames(b, chunk)
        spent += chunk
    if pred(b.read_memory(MOD), b.read_memory(SUB)):
        return
    raise RuntimeError(f"Boot timeout awaiting {label}")


def wait_room(b: MesenBridge, room: int, max_steps: int = 240) -> None:
    """Settle Module07 gameplay in `room` (brightness may stay mid-fade)."""
    for _ in range(max_steps):
        step_frames(b, 4)
        if (
            b.read_memory(MOD) == 0x07
            and b.read_memory(SUB) == 0
            and b.read_memory16(ROOM) == room
            and b.read_memory(INDOORS) == 1
        ):
            # Force full brightness so OAM/sprites are visible for probes.
            if b.read_memory(BRIGHT) != 0x0F:
                b.write_memory(BRIGHT, 0x0F)
            step_frames(b, 8)
            return
    raise RuntimeError(
        f"Timed out waiting for room=${room:03X}; "
        f"got mod=${b.read_memory(MOD):02X} sub=${b.read_memory(SUB):02X} "
        f"room=${b.read_memory16(ROOM):03X} br=${b.read_memory(BRIGHT):02X}"
    )


def find_sprites(b: MesenBridge, sid: int) -> list[int]:
    return [i for i in range(16) if b.read_memory(SPR_STATE + i) and b.read_memory(SPR_TYPE + i) == sid]


def warp_room(b: MesenBridge, room: int) -> None:
    """Enter Room $00C9 via the Module05 entrance path (suite_runner pattern)."""
    pause_wait(b)
    # Abyss world so $00C9 is the Windmill interior with Guru-Guru ($B2).
    b.write_memory(0x7EF3C5, 0x02)
    b.write_memory(0x7EF3CA, 0x40)
    b.write_memory(0x7E0FFF, 0x01)
    b.write_memory(0x7E010E, ENTRANCE_00C9 & 0xFF)
    b.write_memory(0x7E010F, 0x00)
    b.write_memory(0x7E010A, 0x01)
    b.write_memory(0x7E04AA, 0x00)
    b.write_memory(INDOORS, 0x01)
    b.write_memory(SUB, 0x00)
    b.write_memory(0x7E00B0, 0x00)
    b.write_memory(MOD, 0x05)
    wait_room(b, room)
    step_frames(b, 24)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", type=Path, required=True)
    ap.add_argument("--sym", type=Path, default=None)
    ap.add_argument("--seed", type=Path, default=DEFAULT_SEED)
    ap.add_argument("--out", type=Path, default=AFS_OUT)
    args = ap.parse_args()

    rom_path = args.rom.resolve()
    sym_path = (args.sym or rom_path.with_suffix(".sym")).resolve()
    seed_path = args.seed.resolve()
    out_dir = args.out.resolve()
    rom_bytes = rom_path.read_bytes()
    sym_text = sym_path.read_text(encoding="utf-8", errors="replace")
    report: dict = {"rom": str(rom_path), "sha256": hashlib.sha256(rom_bytes).hexdigest(), "checks": {}}

    portal_props = sym_addr(sym_text, "Sprite_Portal_Draw_properties")
    props = list(rom_bytes[pc(portal_props):pc(portal_props) + 4])
    assert props == [0x24, 0xE4, 0x22, 0xE2], f"Portal props {props}"
    report["checks"]["portal_props"] = [f"0x{v:02X}" for v in props]

    leaf_props = sym_addr(sym_text, "DekuLeaf_DrawFrame_properties")
    whirl = list(rom_bytes[pc(leaf_props) + 4:pc(leaf_props) + 16])
    assert whirl[4:8] == [0xE9] * 4, f"Whirlpool f2 props {whirl[4:8]}"
    assert whirl[8:12] == [0x29] * 4, f"Whirlpool f3 props {whirl[8:12]}"
    report["checks"]["whirlpool_props"] = {
        "f2": [f"0x{v:02X}" for v in whirl[4:8]],
        "f3": [f"0x{v:02X}" for v in whirl[8:12]],
    }

    prep = sym_addr(sym_text, "Sprite_DarkLink_Prep")
    prep_pc = pc(prep)
    window = rom_bytes[prep_pc:prep_pc + 0x40]
    assert b"\x0E" in window, "Dark Link Prep missing LDX #$0E immediate"
    report["checks"]["dark_link_prep"] = f"0x{prep:06X}"

    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True)
    test_rom = out_dir / "oos168x.sfc"
    shutil.copy2(rom_path, test_rom)
    home = out_dir / "home"
    (home / "Saves").mkdir(parents=True)
    shutil.copy2(seed_path, home / "Saves/oos168x.srm")

    with NativeSession("spr02-quick-fixes", "SPR-02 T2 Guru-Guru $00C9 + ROM props", out_dir, deadline=180) as session:
        _pid, sock = session.launch_mesen(test_rom, home=home)
        for _ in range(80):
            if sock.exists():
                break
            time.sleep(0.25)
        b = MesenBridge(str(sock), auto_reconnect=False, max_retries=0)
        assert b.ensure_connected(retries=15, delay=0.4)
        rom_sha1 = hashlib.sha1(rom_bytes).hexdigest().lower()
        for _ in range(100):
            if str(b.get_rom_info().get("sha1", "")).lower() == rom_sha1:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("ROM identity did not settle")
        pause_wait(b)
        for _ in range(50):
            if b.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"}).get("success") and b.get_cpu_state():
                break
            time.sleep(0.1)

        step_frames(b, 1)
        wait_until_boot_state(b, lambda m, s: (m == 0x00 and s == 0x08) or m in (0x01, 0x07, 0x09), 2700, 16, "title")
        if b.read_memory(MOD) == 0x00:
            tap_button(b, "Start")
        wait_until_boot_state(b, lambda m, s: (m == 0x01 and s == 0x05) or m in (0x07, 0x09), 400, 8, "file select")
        if b.read_memory(MOD) == 0x01:
            tap_button(b, "Start", settle=16)
        wait_until_boot_state(b, lambda m, s: m in (0x07, 0x09) and s == 0x00, 1800, 16, "gameplay")

        warp_room(b, 0x00C9)
        assert b.read_memory16(ROOM) == 0x00C9
        aa3 = b.read_memory(AA3)
        assert aa3 == 0x22, f"$0AA3=${aa3:02X} expected $22"
        gurus = find_sprites(b, 0xB2)
        for _ in range(48):
            if gurus:
                break
            step_frames(b, 4)
            gurus = find_sprites(b, 0xB2)
        assert gurus, "Guru-Guru ($B2) missing in $00C9"
        # Confirm some non-hidden OAM exists (sprite system drawing)
        oam = b.read_block(OAM, 0x200)
        live = sum(1 for i in range(0, len(oam), 4) if oam[i + 1] != 0xF0)
        assert live >= 1, "No live OAM after room $00C9 load"
        report["checks"]["guru_guru"] = {
            "0AA3": f"0x{aa3:02X}",
            "slots": gurus,
            "live_oam": live,
        }

    (out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print("SPR-02 native PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"SPR-02 native FAIL: {exc}", file=sys.stderr)
        raise
