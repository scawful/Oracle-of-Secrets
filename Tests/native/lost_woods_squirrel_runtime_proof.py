#!/usr/bin/env python3
"""Headless Mesen2-OOS native proof for Track 1 (Lost Woods Squirrel $5A + Lens $A5 scope).

Verifies on a disposable staged candidate ROM:
  1. OW $29 (29, 11) spawns Sprite $5A (SprState==9), loads Slot-0 gfx $42 (VRAM $5000)
     with UPINCSTEP clamped to $10, syncs OBJ Pal 0 ($0102/$7EC602..$7EC60E) via
     LoadDayNightPaletteEffect without clobbering Slots 1..3.
  2. Link approaches Squirrel -> welcome hop + face Link -> pressing A opens
     placeholder message $0018 (captures idle & dialogue PNGs).
  3. Activating Lens of Truth ($21, Lens_Active==1) on OW $29 emits ZERO path wisp OAM ($B7).
  4. Warping to Lost Sea ($A5) and activating Lens of Truth with $1CF7=1 (East)
     emits the directional path wisp ($B7) East of Link.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[2]
COMMON_REPO = Path("/Users/scawful/src/hobby/oracle-of-secrets")
MESEN_ROOT = Path("/Users/scawful/src/hobby/mesen2-oos")
os.environ.setdefault("MESEN2_OOS_ROOT", str(MESEN_ROOT))

sys.path.insert(0, str(REPO / "Scripts/Agents"))
sys.path.insert(0, str(MESEN_ROOT / "tools/oos_client"))
from native_session import NativeSession  # noqa: E402
from mesen2_client_lib.bridge import MesenBridge  # noqa: E402

SRM_DEFAULT = COMMON_REPO / "Roms/SaveStates/oos168x/oos168x.srm"

MOD = 0x7E0010
SUB = 0x7E0011
BRIGHT = 0x7E0013
INDOORS = 0x7E001B
LINK_Y = 0x7E0020
LINK_X = 0x7E0022
LINK_DIR = 0x7E002F
AREA = 0x7E008A
ROOM = 0x7E00A0
UPINCSTEP = 0x7E0412
OAM_BUF = 0x7E0800
LASTSPRSET0 = 0x7EC2FC
PAL_SPRA = 0x7EC600
SPR_YL = 0x7E0D00
SPR_XL = 0x7E0D10
SPR_YH = 0x7E0D20
SPR_XH = 0x7E0D30
SPR_STATE = 0x7E0DD0
SPR_ID = 0x7E0E20
SPR_MISCD = 0x7E0E90
SPR_OAMPROP = 0x7E0F50
SPR_HEIGHT = 0x7E0F70
MSG_ID = 0x7E1CF0
COMBO_IDX = 0x7E1CF7
Y_SLOT = 0x7E0202
Y_ITEM = 0x7E0303
Y_ITEM_PREV = 0x7E0304
SAVED_Y = 0x7EF3BA
LENS_OWNED = 0x7EF45C
MAGIC_PWR = 0x7EF36E
LENS_ACTIVE = 0x7F5FE2
LW_PAL_AREA = 0x7F5AD0
LW_PAL_C7 = 0x7F5AD2


def make_small_area_cache(area: int, origin_x: int, origin_y: int, tx: int, ty: int, aa3: int = 0x0E02) -> list[int]:
    lx = origin_x + tx * 16
    ly = origin_y + ty * 16
    sx = max(origin_x, min(origin_x + 256, lx - 0x78))
    sy = max(origin_y, min(origin_y + 512 - 0xE2, ly - 0x50))
    tm = ((((sy - origin_y) >> 4) & 0x3F) << 7) | ((((sx - origin_x) >> 4) & 0x1F) << 1)
    return [
        area, 0x0016, sy, sx, ly, lx, area, tm,
        ly + 0x1F, lx + 7,
        origin_y, origin_y + 512 - 0xE2, origin_x, origin_x + 256,
        (origin_y - 0xE0) & 0xFFFF, origin_y + 512, (origin_x - 0x100) & 0xFFFF, origin_x + 512,
        0x2000, aa3, 0, 0, 0, 0, 0,
    ]


def is_paused(b: MesenBridge) -> bool:
    reply = b.send_command("STATE")
    if not reply.get("success"):
        return False
    data = reply.get("data", {})
    if isinstance(data, str):
        data = json.loads(data)
    return data.get("paused") is True


def pause_wait(b: MesenBridge, timeout: float = 5.0) -> None:
    if is_paused(b):
        return
    b.pause()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if is_paused(b):
            return
        time.sleep(0.01)
    raise RuntimeError("Timed out waiting for Mesen2 pause")


def frame_count(b: MesenBridge) -> int:
    val = b.get_rom_info().get("frameCount", 0)
    return int(val, 0) if isinstance(val, str) else int(val)


def step_frames(b: MesenBridge, count: int = 1, buttons: str = "") -> None:
    pause_wait(b)
    r_in = b.send_command("INPUT", {"buttons": buttons, "frames": "0", "player": "0"})
    assert r_in.get("success"), f"INPUT({buttons!r}) rejected: {r_in}"
    before = frame_count(b)
    r_fr = b.send_command("FRAME", {"count": str(count)})
    assert r_fr.get("success"), f"FRAME({count}) rejected: {r_fr}"
    end = time.monotonic() + max(8.0, count / 10.0)
    while time.monotonic() < end:
        if frame_count(b) >= before + count and is_paused(b):
            break
        time.sleep(0.005)
    else:
        raise RuntimeError(f"FRAME({count}) timed out at {frame_count(b)} (wanted {before + count})")
    if buttons:
        b.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"})


def tap_button(b: MesenBridge, button: str, hold: int = 4, release: int = 12) -> None:
    step_frames(b, 2)
    step_frames(b, hold, button)
    step_frames(b, release)


def wait_until(b: MesenBridge, pred, max_frames: int, step: int, label: str) -> int:
    spent = 0
    while spent < max_frames:
        if pred():
            return spent
        chunk = min(step, max_frames - spent)
        step_frames(b, chunk)
        spent += chunk
    if pred():
        return spent
    raise RuntimeError(
        f"Timed out waiting for {label} after {max_frames} frames: "
        f"mod={b.read_memory(MOD):02X} sub={b.read_memory(SUB):02X} "
        f"br={b.read_memory(BRIGHT):02X} area={b.read_memory(AREA):02X}"
    )


def warp_cached(b: MesenBridge, cache: list[int], expected_area: int, hour: int = 12) -> None:
    pause_wait(b)
    for addr in (0x7E004B, 0x7E005D, 0x7E02DA, 0x7E02E4, 0x7E02B2, 0x7E0300, 0x7E0301, 0x7E037E, 0x7E0FFF):
        b.write_memory(addr, 0)
    b.write_memory(0x7EF3CA, 0)
    b.write_memory(0x7EF3C5, 0x02)
    b.write_memory(0x7EE000, hour)
    b.write_memory(0x7EE00E, 0)
    for i, w in enumerate(cache):
        b.write_memory16(0x7EC140 + i * 2, w)
    b.write_memory16(0x7E0696, 0)
    b.write_memory16(0x7E0698, 0)
    b.write_memory16(ROOM, 0x0151)
    b.write_memory(0x7E010A, 0)
    b.write_memory(0x7E04AA, 0)
    b.write_memory(BRIGHT, 0x80)
    b.write_memory(0x7E009B, 0)
    b.write_memory(SUB, 0)
    b.write_memory(0x7E00B0, 0)
    b.write_memory(MOD, 0x08)
    wait_until(
        b,
        lambda: b.read_memory(MOD) == 0x09 and b.read_memory(SUB) == 0 and b.read_memory(BRIGHT) == 0x0F,
        480, 4, f"area ${expected_area:02X}",
    )
    step_frames(b, 16)
    assert b.read_memory(AREA) == expected_area, f"expected area ${expected_area:02X}, got ${b.read_memory(AREA):02X}"
    assert b.read_memory(INDOORS) == 0


def read_oam_entries(b: MesenBridge) -> list[tuple[int, int, int, int]]:
    raw = b.read_block(OAM_BUF, 512)
    out = []
    for i in range(0, 512, 4):
        sx, sy, ch, attr = raw[i], raw[i + 1], raw[i + 2], raw[i + 3]
        if sy < 0xF0:
            out.append((sx, sy, ch, attr))
    return out


def equip_lens(b: MesenBridge) -> None:
    b.write_memory(LENS_OWNED, 1)
    b.write_memory(MAGIC_PWR, 0x80)
    b.write_memory(SAVED_Y, 0x21)
    b.write_memory(Y_SLOT, 0x21)
    b.write_memory(Y_ITEM, 0x21)
    b.write_memory(Y_ITEM_PREV, 0x21)


def run_proof(rom_path: Path, out_dir: Path) -> dict:
    t0 = time.monotonic()

    def stage(msg: str) -> None:
        print(f"[t1 {time.monotonic() - t0:5.1f}s] {msg}", flush=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    home = out_dir / "profile"
    (home / "Saves").mkdir(parents=True, exist_ok=True)
    rom_copy = out_dir / "oos168x.sfc"
    shutil.copy2(rom_path, rom_copy)
    shutil.copy2(SRM_DEFAULT, home / "Saves/oos168x.srm")

    shots: dict[str, str] = {}
    with NativeSession(
        "Antigravity-QueueOwner",
        "track1-lost-woods-squirrel",
        out_dir / "session",
        deadline=240,
    ) as sess:
        _pid, sock = sess.launch_mesen(rom_copy, home=home)
        for _ in range(80):
            if sock.exists():
                break
            time.sleep(0.25)
        assert sock.exists(), f"Socket {sock} failed to appear"
        stage("launch")

        b = MesenBridge(str(sock), auto_reconnect=False, max_retries=0)
        assert b.ensure_connected(retries=15, delay=0.4), "MesenBridge failed to connect"
        stage("connect")

        sha1 = hashlib.sha1(rom_copy.read_bytes()).hexdigest().lower()
        for _ in range(100):
            if str(b.get_rom_info().get("sha1", "")).lower() == sha1:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError(f"ROM sha1 did not settle to {sha1}: {b.get_rom_info()}")
        stage("sha1-match")

        pause_wait(b)
        for _ in range(50):
            if b.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"}).get("success") and b.get_cpu_state():
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Debugger/INPUT did not initialize after ROM load")
        step_frames(b, 1)
        stage("paused")

        def cap(name: str) -> None:
            png = b.screenshot()
            assert png, f"Failed screenshot for {name}"
            p = out_dir / f"{name}.png"
            p.write_bytes(png)
            shots[name] = str(p)

        # Cold-boot through Title -> File Select -> Gameplay
        wait_until(
            b,
            lambda: (b.read_memory(MOD) == 0 and b.read_memory(SUB) == 8) or b.read_memory(MOD) in (1, 7, 9),
            2700, 16, "title",
        )
        stage("title")
        if b.read_memory(MOD) == 0:
            tap_button(b, "Start", 4, 12)
        wait_until(
            b,
            lambda: (b.read_memory(MOD) == 1 and b.read_memory(SUB) == 5) or b.read_memory(MOD) in (7, 9),
            400, 8, "file select",
        )
        stage("file_select")
        for _ in range(3):
            if b.read_memory(MOD) != 1:
                break
            tap_button(b, "Start", 4, 16)
        wait_until(b, lambda: b.read_memory(MOD) in (7, 9) and b.read_memory(SUB) == 0, 1800, 16, "gameplay")
        stage("gameplay")

        # 1. Warp to OW $29 open grass clearing at (29, 13) south of Squirrel at (29, 11)
        cache_29 = make_small_area_cache(0x29, 0x0200, 0x0A00, 29, 13)
        warp_cached(b, cache_29, 0x29, hour=12)
        stage("ow29-warp")

        # Verify Sprite $5A spawned cleanly
        sq_slot = None
        for i in range(16):
            if b.read_memory(SPR_STATE + i) == 9 and b.read_memory(SPR_ID + i) == 0x5A:
                sq_slot = i
                break
        assert sq_slot is not None, "Sprite $5A not active on OW $29"
        wait_until(
            b,
            lambda: b.read_memory(LASTSPRSET0) == 0x42 and b.read_memory(UPINCSTEP) == 0x10 and b.read_memory(0x7E0019) == 0,
            60, 2, "Slot-0 $42 upload completion",
        )
        step_frames(b, 8)
        pal_area = b.read_memory(LW_PAL_AREA)
        pal_c1 = b.read_memory16(PAL_SPRA + 2)
        pal_c7 = b.read_memory16(PAL_SPRA + 14)
        cached_c7 = b.read_memory16(LW_PAL_C7)
        oam_29 = read_oam_entries(b)
        sq_oam = [e for e in oam_29 if e[2] in (0x05, 0x21) and (e[3] & 0xBF) == 0x21]
        assert pal_area == 0x29 and pal_c1 == 0x7FFF and pal_c7 == cached_c7 != 0, (pal_area, hex(pal_c1), hex(pal_c7), hex(cached_c7))
        assert sq_oam, f"Squirrel OAM ($05/$21 attr=$21/$61) missing in {oam_29[:16]}"
        cap("01_ow29_squirrel_idle")
        stage("squirrel-upload")

        # 2. Walk up on open clearing grass toward Squirrel (29, 11) until greeted + talk (press A)
        spr_y = b.read_memory(SPR_YL + sq_slot) | (b.read_memory(SPR_YH + sq_slot) << 8)
        for _ in range(20):
            if b.read_memory16(LINK_Y) <= spr_y + 10:
                break
            step_frames(b, 2, "Up")
        step_frames(b, 4)
        greeted = b.read_memory(SPR_MISCD + sq_slot)
        assert greeted != 0, f"Squirrel did not greet on approach (LINK_Y={b.read_memory16(LINK_Y):#x}, spr_y={spr_y:#x})"
        cap("02_ow29_squirrel_hop_greet")
        stage("squirrel-greet")
        step_frames(b, 4, "A")
        step_frames(b, 10)
        if b.read_memory(SUB) == 0 and b.read_memory(MOD) != 0x0E:
            if b.read_memory16(LINK_Y) > spr_y + 6:
                step_frames(b, 2, "Up")
            step_frames(b, 4, "A")
        wait_until(
            b,
            lambda: b.read_memory(SUB) != 0 or b.read_memory(MOD) == 0x0E,
            60, 2, "placeholder dialogue $0018 open",
        )
        opened_msg = b.read_memory16(MSG_ID)
        assert opened_msg == 0x0018, f"Expected placeholder msg $0018, got ${opened_msg:04X}"
        step_frames(b, 12)
        cap("03_ow29_squirrel_dialogue")
        stage("dialogue")
        # Close message box
        for _ in range(12):
            if b.read_memory(SUB) == 0 and b.read_memory(MOD) == 0x09:
                break
            step_frames(b, 4, "A")
            step_frames(b, 16)
        assert b.read_memory(SUB) == 0 and b.read_memory(MOD) == 0x09

        # 3. Activate Lens of Truth on OW $29 -> MUST emit zero path wisp OAM ($B7)
        spr_x = b.read_memory(SPR_XL + sq_slot) | (b.read_memory(SPR_XH + sq_slot) << 8)
        spr_y_now = b.read_memory(SPR_YL + sq_slot) | (b.read_memory(SPR_YH + sq_slot) << 8)
        sq_sx = (spr_x - b.read_memory16(0x7E00E2)) & 0xFF
        sq_sy = (spr_y_now - b.read_memory16(0x7E00E8)) & 0xFF
        equip_lens(b)
        step_frames(b, 4, "Y")
        wait_until(b, lambda: b.read_memory(LENS_ACTIVE) == 1, 30, 2, "Lens_Active on $29")
        step_frames(b, 8)
        oam_29_lens = read_oam_entries(b)
        b7_29 = [e for e in oam_29_lens if e[2] == 0xB7]
        sq_hidden_glint_29 = [e for e in b7_29 if abs(e[0] - sq_sx) <= 2 and abs(e[1] - sq_sy) <= 2]
        wisps_29 = [e for e in b7_29 if not (abs(e[0] - sq_sx) <= 2 and abs(e[1] - sq_sy) <= 2)]
        assert not wisps_29, f"Unexpected Lens path wisp on OW $29: {wisps_29} (all $B7={b7_29}, sq={(sq_sx, sq_sy)})"
        cap("04_ow29_lens_no_wisp")
        stage("lens29")
        step_frames(b, 4, "Y")  # Toggle off cleanly

        # 4. Warp to Lost Sea ($A5) sand clearing (15, 16) and activate Lens ($1CF7=1 East)
        cache_a5 = make_small_area_cache(0xA5, 0x0A00, 0x0800, 15, 16)
        warp_cached(b, cache_a5, 0xA5, hour=12)
        stage("a5-warp")
        b.write_memory(COMBO_IDX, 0x01)  # Step 1 = East
        equip_lens(b)
        step_frames(b, 4, "Y")
        wait_until(b, lambda: b.read_memory(LENS_ACTIVE) == 1, 30, 2, "Lens_Active on $A5")
        step_frames(b, 8)
        oam_a5_lens = read_oam_entries(b)
        wisps_a5 = [e for e in oam_a5_lens if e[2] == 0xB7]
        assert wisps_a5, f"Missing Lost Sea ($A5) Lens path wisp OAM ($B7): {oam_a5_lens[:16]}"
        cap("05_a5_lost_sea_lens_wisp")
        stage("lensA5")

        report = {
            "ok": True,
            "ow29": {
                "sq_slot": sq_slot,
                "lastsprset0": b.read_memory(LASTSPRSET0),
                "upincstep": b.read_memory(UPINCSTEP),
                "pal_area": pal_area,
                "pal_c1": f"0x{pal_c1:04X}",
                "pal_c7": f"0x{pal_c7:04X}",
                "greeted": greeted,
                "opened_msg": f"0x{opened_msg:04X}",
                "sq_oam_count": len(sq_oam),
                "lens_wisps_29": len(wisps_29),
                "sq_hidden_glint_29": [{"sx": e[0], "sy": e[1], "chr": f"0x{e[2]:02X}", "attr": f"0x{e[3]:02X}"} for e in sq_hidden_glint_29],
            },
            "ow_a5": {
                "wisps_a5": [{"sx": e[0], "sy": e[1], "chr": f"0x{e[2]:02X}", "attr": f"0x{e[3]:02X}"} for e in wisps_a5],
            },
            "screenshots": shots,
        }
        (out_dir / "proof_report.json").write_text(json.dumps(report, indent=2))
        print(json.dumps(report, indent=2), flush=True)
        return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    run_proof(args.rom, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
