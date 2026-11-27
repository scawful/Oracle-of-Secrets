#!/usr/bin/env python3
"""Headless Mesen2-OOS playable proof for Slice 1:
  SW $80 Old Maku Tree camera pan up -> $20 -> mouth-open overlay ($04C6=6)
  -> pan back -> natural walk into Room $0012 (Hall of Secrets) -> Impa speaks
  (0, 1, and 7 essence tiers + Impa_SetSpawnPointFlag $7EF3D6 |= $04).

Run inside Scripts/Agents/native_session.py (or directly, which uses NativeSession).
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
CAM_Y = 0x7E00E8
LOCK_LINK = 0x7E02E4
GLADE_CAM_Y = 0x7E02B9
OVERLAY_ID = 0x7E04C6
SPR_STATE = 0x7E0DD0
SPR_ACTION = 0x7E0D80
SPR_ID = 0x7E0E20
SPR_XL = 0x7E0D10
SPR_XH = 0x7E0D30
SPR_YL = 0x7E0D00
SPR_YH = 0x7E0D20
MSG_ID = 0x7E1CF0

# SW $80 Maku mouth Map16 buffer offsets ($7E2000 + offset)
MOUTH_TL = 0x7E258E
MOUTH_TR = 0x7E2590
MOUTH_BL = 0x7E260E
MOUTH_BR = 0x7E2610

# SRAM addresses
OWFLG80 = 0x7EF300
SWORD = 0x7EF359
SPAWN_BYTE = 0x7EF372
CRYSTALS = 0x7EF37A
GAMESTATE = 0x7EF3C5
OOSPROG2 = 0x7EF3C6
MAPICON = 0x7EF3C7
MAKU_QUEST = 0x7EF3D4
OOSPROG = 0x7EF3D6


def make_sw80_cache(tx: int, ty: int) -> list[int]:
    lx = tx * 16
    ly = ty * 16
    sx = 0x0000
    sy = max(0x0000, min(0x0120, ly - 0x78))
    tm = (((sy >> 4) & 0x3F) << 7) | (((sx >> 4) & 0x1F) << 1)
    return [
        0x0080, 0x0016, sy, sx, ly, lx, 0x0080, tm,
        ly + 0x1F, lx + 7,
        0x0000, 0x0120, 0x0000, 0x0000,
        0xFF20, 0xFFFC, 0xFF20, 0x0004,
        0x2000, 0x0E02, 0, 0, 0, 0, 0,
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
    end = time.monotonic() + max(10.0, count / 10.0)
    while time.monotonic() < end:
        if frame_count(b) >= before + count and is_paused(b):
            break
        time.sleep(0.005)
    else:
        raise RuntimeError(f"FRAME({count}) timed out at {frame_count(b)} (wanted {before + count})")
    if buttons:
        b.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"})


def tap_button(b: MesenBridge, button: str, hold: int = 4, release: int = 10) -> None:
    step_frames(b, 2)
    step_frames(b, hold, button)
    step_frames(b, release)


def wait_until(b: MesenBridge, pred, max_frames: int, step: int, label: str, buttons: str = "") -> int:
    spent = 0
    while spent < max_frames:
        if pred():
            return spent
        chunk = min(step, max_frames - spent)
        step_frames(b, chunk, buttons=buttons)
        spent += chunk
    if pred():
        return spent
    raise RuntimeError(
        f"Timed out waiting for {label} after {max_frames} frames: "
        f"mod={b.read_memory(MOD):02X} sub={b.read_memory(SUB):02X} "
        f"br={b.read_memory(BRIGHT):02X} area={b.read_memory(AREA):02X} "
        f"room={b.read_memory16(ROOM):04X} x={b.read_memory16(LINK_X):04X} "
        f"y={b.read_memory16(LINK_Y):04X} camY={b.read_memory16(CAM_Y):04X} "
        f"ov={b.read_memory(OVERLAY_ID):02X} msg={b.read_memory16(MSG_ID):04X}"
    )


def find_sprite(b: MesenBridge, spr_id: int) -> int | None:
    for i in range(16):
        if b.read_memory(SPR_STATE + i) == 9 and b.read_memory(SPR_ID + i) == spr_id:
            return i
    return None


def warp_sw80(b: MesenBridge, tx: int, ty: int) -> None:
    pause_wait(b)
    for addr in (0x7E004B, 0x7E005D, 0x7E02DA, 0x7E02E4, 0x7E02B2, 0x7E02B9,
                 0x7E0300, 0x7E0301, 0x7E037E, 0x7E04C6, 0x7E0FFC, 0x7E0FFF):
        b.write_memory(addr, 0)
    # Post-Abyss state right before first Maku briefing
    b.write_memory(0x7EF3CA, 0x00)
    b.write_memory(GAMESTATE, 0x02)
    b.write_memory(OWFLG80, 0x01)      # KydrogFaroreRemoved = 1 (mouth bit $20 clear)
    b.write_memory(OOSPROG2, 0x04)     # Kydrog encounter done (Impa spawns in Room $0012!)
    b.write_memory(MAKU_QUEST, 0x00)   # Not met Old Maku yet
    b.write_memory(OOSPROG, 0x00)
    b.write_memory(CRYSTALS, 0x00)
    b.write_memory(SWORD, 0x01)
    b.write_memory(0x7EF3CC, 0x00)     # No active follower
    b.write_memory(0x7EE000, 12)       # Noon lighting for crisp captures
    b.write_memory(0x7EE00E, 0)

    cache = make_sw80_cache(tx, ty)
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
        480, 4, "SW $80 load",
    )
    step_frames(b, 12)
    assert b.read_memory(AREA) == 0x80, f"expected SW $80, got ${b.read_memory(AREA):02X}"
    assert b.read_memory(INDOORS) == 0


def run_proof(rom_path: Path, out_dir: Path, shot_dir: Path) -> dict:
    t0 = time.monotonic()

    def stage(msg: str) -> None:
        print(f"[maku-proof {time.monotonic() - t0:5.1f}s] {msg}", flush=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    shot_dir.mkdir(parents=True, exist_ok=True)
    home = out_dir / "profile"
    (home / "Saves").mkdir(parents=True, exist_ok=True)
    rom_copy = out_dir / "oos168x_maku.sfc"
    shutil.copy2(rom_path, rom_copy)
    # Copy matching .build.json sidecar so rom_guard.py verifies lineage!
    sidecar = rom_path.with_suffix(".build.json")
    if sidecar.is_file():
        shutil.copy2(sidecar, rom_copy.with_suffix(".build.json"))
    shutil.copy2(SRM_DEFAULT, home / "Saves/oos168x_maku.srm")

    shots: dict[str, str] = {}
    metrics: dict[str, object] = {}

    with NativeSession(
        "maku-story",
        "maku-mouth-impa-proof",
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
            raise RuntimeError(f"ROM sha1 did not settle to {sha1}")

        pause_wait(b)
        for _ in range(50):
            if b.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"}).get("success") and b.get_cpu_state():
                break
            time.sleep(0.1)
        step_frames(b, 1)

        def cap(filename: str) -> str:
            png = b.screenshot()
            assert png, f"Failed screenshot for {filename}"
            p = shot_dir / filename
            p.write_bytes(png)
            shots[filename] = str(p)
            return str(p)

        # Boot Title -> File Select -> Gameplay
        wait_until(
            b,
            lambda: (b.read_memory(MOD) == 0 and b.read_memory(SUB) == 8) or b.read_memory(MOD) in (1, 7, 9),
            2700, 16, "title",
        )
        if b.read_memory(MOD) == 0:
            tap_button(b, "Start", 4, 12)
        wait_until(
            b,
            lambda: (b.read_memory(MOD) == 1 and b.read_memory(SUB) == 5) or b.read_memory(MOD) in (7, 9),
            400, 8, "file select",
        )
        for _ in range(3):
            if b.read_memory(MOD) != 1:
                break
            tap_button(b, "Start", 4, 16)
        wait_until(b, lambda: b.read_memory(MOD) in (7, 9) and b.read_memory(SUB) == 0, 1800, 16, "gameplay")
        stage("gameplay")

        # 1. Load SW $80 south of Old Maku Tree (0x9E at (112,224)) at tile (7, 19) -> (112, 304)
        # so dist=80 >= $34 and Link approaches naturally before pan starts.
        warp_sw80(b, 7, 19)
        maku_slot = find_sprite(b, 0x9E)
        assert maku_slot is not None, "Sprite_MakuTree ($9E) not active on SW $80"
        assert b.read_memory(GLADE_CAM_Y) == 0, f"Pan should not start before approach, got {b.read_memory(GLADE_CAM_Y):02X}"
        sealed_tiles = [
            b.read_memory16(MOUTH_TL),
            b.read_memory16(MOUTH_TR),
            b.read_memory16(MOUTH_BL),
            b.read_memory16(MOUTH_BR),
        ]
        assert sealed_tiles == [0x0C02, 0x0C00, 0x0C03, 0x0C07], f"Mouth not sealed on entry: {[hex(x) for x in sealed_tiles]}"
        cam_y_start = b.read_memory16(CAM_Y)
        metrics["sw80_cam_y_start"] = cam_y_start
        metrics["mouth_sealed_tiles"] = [f"0x{x:04X}" for x in sealed_tiles]
        cap("maku_01_sealed_approach.png")
        stage(f"sw80-sealed camY=${cam_y_start:04X} slot={maku_slot}")

        # 2. Walk Link north toward Old Maku Tree until camera pan starts (GladeCameraTargetY == $1A)
        wait_until(
            b,
            lambda: b.read_memory(GLADE_CAM_Y) == 0x1A,
            240, 2, "Maku camera pan start", buttons="Up",
        )
        # SprMiscC ($0DE0+slot) stores the exact saved pre-talk camY >> 1 at trigger time.
        saved_cam_y = b.read_memory(0x7E0DE0 + maku_slot) * 2
        cam_y_pre_pan = b.read_memory16(CAM_Y)
        metrics["cam_y_saved_at_trigger"] = saved_cam_y
        metrics["cam_y_pre_pan"] = cam_y_pre_pan
        stage(f"pan-started saved=${saved_cam_y:04X} camY=${cam_y_pre_pan:04X} target=$0034")

        # Wait for smooth pan arrival + message $0020 opening ($10 == $0E)
        wait_until(
            b,
            lambda: b.read_memory(MOD) == 0x0E and b.read_memory16(MSG_ID) == 0x0020,
            180, 2, "Maku $20 dialogue after pan",
        )
        step_frames(b, 35)  # Let text render cleanly in bottom [W:02] box
        cam_y_at_dialogue = b.read_memory16(CAM_Y)
        metrics["cam_y_at_dialogue"] = cam_y_at_dialogue
        assert cam_y_at_dialogue == 0x0034, f"Expected camY $0034 at $20, got ${cam_y_at_dialogue:04X}"
        cap("maku_02_pan_dialogue_20.png")
        stage(f"dialogue-20-open camY=${cam_y_at_dialogue:04X}")

        # 3. Advance through legacy 14-box $0020 (hold B for fast scroll + tap A)
        # until dialogue closes and mouth-open overlay ($04C6=6) starts.
        for _ in range(700):
            if b.read_memory(MOD) == 0x09 and b.read_memory(OVERLAY_ID) == 0x06:
                break
            step_frames(b, 4, buttons="A,B")
            step_frames(b, 4, buttons="B")
        assert b.read_memory(OVERLAY_ID) == 0x06, (
            f"Expected overlay $04C6=6 after $20, got mod={b.read_memory(MOD):02X} ov={b.read_memory(OVERLAY_ID):02X}"
        )
        stage("mouth-overlay-started")

        # Capture mid-opening (upper arch cracked open: MOUTH_TL == 0x0CCC)
        wait_until(
            b,
            lambda: b.read_memory16(MOUTH_TL) == 0x0CCC,
            120, 2, "mouth upper arch open",
        )
        step_frames(b, 6)
        cap("maku_03_mouth_opening.png")
        stage("mouth-half-open-captured")

        # Wait for overlay finish + smooth pan back down to Link + control unlocked
        wait_until(
            b,
            lambda: b.read_memory(OVERLAY_ID) == 0
            and b.read_memory(GLADE_CAM_Y) == 0
            and b.read_memory(LOCK_LINK) == 0
            and b.read_memory(SPR_ACTION + maku_slot) == 3,
            240, 4, "mouth open + pan back to Link",
        )
        open_tiles = [
            b.read_memory16(MOUTH_TL),
            b.read_memory16(MOUTH_TR),
            b.read_memory16(MOUTH_BL),
            b.read_memory16(MOUTH_BR),
        ]
        assert open_tiles == [0x0CCC, 0x0CCD, 0x0CCE, 0x0CD5], f"Unexpected open tiles: {[hex(x) for x in open_tiles]}"
        owflg80 = b.read_memory(OWFLG80)
        assert (owflg80 & 0x21) == 0x21, f"Expected OWFLG80 bit $20 & $01 set, got ${owflg80:02X}"
        cam_y_returned = b.read_memory16(CAM_Y)
        assert abs(cam_y_returned - saved_cam_y) <= 2, (
            f"Expected camY to return to saved ${saved_cam_y:04X}, got ${cam_y_returned:04X}"
        )
        metrics["mouth_open_tiles"] = [f"0x{x:04X}" for x in open_tiles]
        metrics["owflg80_after"] = f"0x{owflg80:02X}"
        metrics["cam_y_returned"] = cam_y_returned
        cap("maku_04_mouth_open_pan_back.png")
        stage(f"mouth-open-complete camY=${cam_y_returned:04X} (saved=${saved_cam_y:04X}) owflg80=${owflg80:02X}")

        # 4. Walk naturally north into Maku's open mouth -> Room $0012 (Hall of Secrets)!
        # Nudge Link's X onto the mouth centerline (116..126) then walk Up.
        cur_x = b.read_memory16(LINK_X)
        if cur_x < 116:
            wait_until(b, lambda: b.read_memory16(LINK_X) >= 118, 90, 2, "align mouth X right", buttons="Right")
        elif cur_x > 126:
            wait_until(b, lambda: b.read_memory16(LINK_X) <= 124, 90, 2, "align mouth X left", buttons="Left")
        wait_until(
            b,
            lambda: b.read_memory(MOD) == 0x07 and b.read_memory(SUB) == 0 and b.read_memory16(ROOM) == 0x0012 and b.read_memory(BRIGHT) == 0x0F,
            360, 4, "enter Hall of Secrets Room $0012", buttons="Up",
        )
        step_frames(b, 12)
        impa_slot = find_sprite(b, 0x76)
        assert impa_slot is not None, "Impa (Sprite $76) did not spawn in Room $0012"
        impa_x = b.read_memory(SPR_XL + impa_slot) | (b.read_memory(SPR_XH + impa_slot) << 8)
        impa_y = b.read_memory(SPR_YL + impa_slot) | (b.read_memory(SPR_YH + impa_slot) << 8)
        stage(f"room-0012-entered impa_slot={impa_slot} pos=({impa_x},{impa_y}) link=({b.read_memory16(LINK_X)},{b.read_memory16(LINK_Y)})")

        # Walk right up against Impa's south hitbox inside Hall of Secrets
        if b.read_memory16(LINK_X) > impa_x + 4:
            wait_until(b, lambda: b.read_memory16(LINK_X) <= impa_x + 2, 180, 2, "align Impa X left", buttons="Left")
        elif b.read_memory16(LINK_X) < impa_x - 4:
            wait_until(b, lambda: b.read_memory16(LINK_X) >= impa_x - 2, 180, 2, "align Impa X right", buttons="Right")
        if b.read_memory16(LINK_Y) > impa_y + 14:
            wait_until(
                b,
                lambda: b.read_memory16(LINK_Y) <= impa_y + 16,
                300, 2, "approach Impa Y", buttons="Up",
            )
        step_frames(b, 12, buttons="Up")  # press right against Impa facing north

        def talk_to_impa(label: str) -> None:
            for _ in range(4):
                if b.read_memory(MOD) == 0x0E:
                    return
                step_frames(b, 4, buttons="Up")
                step_frames(b, 4, buttons="A")
                step_frames(b, 6)
            wait_until(b, lambda: b.read_memory(MOD) == 0x0E, 40, 2, label)

        # Talk to Impa at 0 essences -> $001E + Impa_SetSpawnPointFlag ($7EF3D6 |= $04, $7EF372 heart refill)
        b.write_memory(SPAWN_BYTE, 0x00)
        talk_to_impa("Impa 0-essence dialogue")
        impa_msg_0 = b.read_memory16(MSG_ID)
        oosprog_after = b.read_memory(OOSPROG)
        spawn_after = b.read_memory(SPAWN_BYTE)
        step_frames(b, 28)
        cap("maku_05_hall_impa_speaks.png")
        assert impa_msg_0 == 0x001E, f"Expected Impa 0-essence msg $001E, got ${impa_msg_0:04X}"
        assert (oosprog_after & 0x04) == 0x04, f"Expected OOSPROG bit $04 set, got ${oosprog_after:02X}"
        assert spawn_after != 0x00, f"Expected $7EF372 heart-fill triggered by Impa_SetSpawnPointFlag, got ${spawn_after:02X}"
        stage(f"impa-0-essences msg=${impa_msg_0:04X} oosprog=${oosprog_after:02X} fill=${spawn_after:02X}")

        # Close dialogue, verify 1-essence ($01CB) and 7-essence ($0027) live dispatch!
        def dismiss_dialogue() -> None:
            for _ in range(120):
                if b.read_memory(MOD) == 0x07 and b.read_memory(SUB) == 0:
                    b.write_memory(SPAWN_BYTE, 0x00)  # clear heart-refill busy state
                    step_frames(b, 16)
                    return
                step_frames(b, 4, buttons="A,B")
                step_frames(b, 4, buttons="B")
            raise RuntimeError("Dialogue did not dismiss")

        dismiss_dialogue()
        b.write_memory(CRYSTALS, 0x02)  # 1 essence (D1)
        step_frames(b, 8)
        talk_to_impa("Impa 1-essence dialogue")
        impa_msg_1 = b.read_memory16(MSG_ID)
        assert impa_msg_1 == 0x01CB, f"Expected Impa 1-essence msg $01CB, got ${impa_msg_1:04X}"
        dismiss_dialogue()

        b.write_memory(CRYSTALS, 0x7F)  # 7 essences
        step_frames(b, 8)
        talk_to_impa("Impa 7-essence dialogue")
        impa_msg_7 = b.read_memory16(MSG_ID)
        assert impa_msg_7 == 0x0027, f"Expected Impa 7-essence msg $0027, got ${impa_msg_7:04X}"
        dismiss_dialogue()
        stage(f"impa-progression-verified 0=${impa_msg_0:04X} 1=${impa_msg_1:04X} 7=${impa_msg_7:04X}")

        metrics["impa_msgs"] = {
            "0_essences": f"0x{impa_msg_0:04X}",
            "1_essence": f"0x{impa_msg_1:04X}",
            "7_essences": f"0x{impa_msg_7:04X}",
        }
        metrics["oosprog_after_impa"] = f"0x{oosprog_after:02X}"
        metrics["spawn_byte_after_impa"] = f"0x{spawn_after:02X}"

    report = {
        "status": "PASS",
        "rom": str(rom_path),
        "rom_sha256": hashlib.sha256(rom_path.read_bytes()).hexdigest(),
        "metrics": metrics,
        "screenshots": shots,
    }
    (out_dir / "proof_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--shot-dir", type=Path, required=True)
    args = ap.parse_args()
    report = run_proof(args.rom.resolve(), args.out_dir.resolve(), args.shot_dir.resolve())
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
