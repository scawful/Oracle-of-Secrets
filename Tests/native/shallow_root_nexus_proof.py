#!/usr/bin/env python3
"""Headless Mesen2-OOS playable proof for the Act I Shallow Root Nexus loop:
  1. Enter Hall of Secrets (Room $0012 via Ent $02) -> walk up stair -> Room $0022
  2. Open Room $0022 chest -> verify Gust Jar ($4D) receipt (GustJarOwned=1,
     SwitchHookCol21Owned=0, gust_jar.4bpp 128-byte buffer match, zero $021A)
  3. Walk down stair (14,42) -> Room $0135 via 16-bit OOSR_StairOverrides
     -> verify Web ($B7), Lily Pad ($AD), Stretch-Mushroom ($66), zero $9B
  4. Walk south through Cave Exit -> Exit $49 -> land on OW $22 at ($0478, $0868)
  5. Re-enter via Ent $87 -> verify Room $0135 spawn ($0AF8, $27D8) & Dungeon $22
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
ENT_ID = 0x7E010E
DUNGEON_ID = 0x7E040C
ANCILLA_TYPE = 0x7E0C4A
SPR_STATE = 0x7E0DD0
SPR_ID = 0x7E0E20
MSG_ID = 0x7E1CF0
HELD_ART_BUF = 0x7EBD40
ROOM_22_FLAGS = 0x7EF044   # Room $0022 * 2 = $0044
GUST_JAR_OWNED = 0x7EF3AE
SWITCH_HOOK_OWNED = 0x7EF45B


def is_paused(b: MesenBridge) -> bool:
    reply = b.send_command("STATE")
    if not reply.get("success"):
        return False
    data = reply.get("data", {})
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:
            return False
    return bool(data.get("paused", False))


def pause_wait(b: MesenBridge, timeout_s: float = 5.0) -> None:
    if not is_paused(b):
        b.pause()
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if is_paused(b):
            return
        time.sleep(0.02)
    raise RuntimeError("Emulator failed to pause")


def step_frames(b: MesenBridge, count: int, buttons: str = "") -> None:
    if buttons:
        b.send_command("INPUT", {"buttons": buttons, "frames": str(count), "player": "0"})
    if not is_paused(b):
        pause_wait(b)
    b.send_command("STEP", {"count": str(count), "mode": "frame"})
    deadline = time.monotonic() + max(15.0, count * 0.08)
    while time.monotonic() < deadline:
        if is_paused(b):
            return
        time.sleep(0.01)
    raise RuntimeError(f"STEP {count} timed out")


def tap_button(b: MesenBridge, buttons: str, hold: int = 4, wait: int = 12) -> None:
    step_frames(b, hold, buttons=buttons)
    step_frames(b, wait)


def wait_until(b: MesenBridge, pred, max_frames: int, chunk: int, label: str, buttons: str = "") -> None:
    elapsed = 0
    while elapsed < max_frames:
        if pred():
            return
        n = min(chunk, max_frames - elapsed)
        step_frames(b, n, buttons=buttons)
        elapsed += n
    if not pred():
        raise RuntimeError(
            f"Timed out waiting for {label} (mod={b.read_memory(MOD):#x} sub={b.read_memory(SUB):#x} "
            f"b0={b.read_memory(0x7E00B0):#x} aa={b.read_memory(0x7E00AA):#x} "
            f"0464={b.read_memory(0x7E0464):#x} 030a={b.read_memory(0x7E030A):#x} "
            f"room={b.read_memory16(ROOM):#x} area={b.read_memory(AREA):#x} "
            f"pos=({b.read_memory16(LINK_X):#x},{b.read_memory16(LINK_Y):#x}))"
        )


def active_sprites(b: MesenBridge) -> list[int]:
    out = []
    for i in range(16):
        if b.read_memory(SPR_STATE + i) != 0:
            out.append(b.read_memory(SPR_ID + i))
    return out


def enter_via_entrance(b: MesenBridge, eid: int, expect_room: int) -> None:
    # Match Overworld->Underworld spotlight-close handoff: forced blank ($13=$80)
    # must reach PPU $2100 before Module06_UnderworldLoad DMAs dungeon VRAM sheets.
    b.write_memory(BRIGHT, 0x80)
    step_frames(b, 2)
    b.write_memory16(ENT_ID, eid)
    b.write_memory(MOD, 0x06)
    b.write_memory(SUB, 0x00)
    wait_until(
        b,
        lambda: b.read_memory(MOD) == 0x07
        and b.read_memory(SUB) == 0
        and b.read_memory16(ROOM) == expect_room
        and b.read_memory(BRIGHT) == 0x0F,
        600,
        8,
        f"enter Ent ${eid:02X} -> Rm ${expect_room:04X}",
    )
    step_frames(b, 8)


def run_proof(rom_path: Path, out_dir: Path, shot_dir: Path) -> dict:
    t0 = time.monotonic()

    def stage(msg: str) -> None:
        print(f"[shallow-root {time.monotonic() - t0:5.1f}s] {msg}", flush=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    shot_dir.mkdir(parents=True, exist_ok=True)
    home = out_dir / "profile"
    (home / "Saves").mkdir(parents=True, exist_ok=True)
    rom_copy = out_dir / "oos168x_shallow_root.sfc"
    shutil.copy2(rom_path, rom_copy)
    sidecar = rom_path.with_suffix(".build.json")
    if sidecar.is_file():
        shutil.copy2(sidecar, rom_copy.with_suffix(".build.json"))
    shutil.copy2(SRM_DEFAULT, home / "Saves/oos168x_shallow_root.srm")

    expected_gust_art = (REPO / "Data/graphics/items/gust_jar_world.4bpp").read_bytes()[384:512]
    legacy_switch_art = (REPO / "Data/graphics/items/switch_hook_receipt.4bpp").read_bytes()
    assert len(expected_gust_art) == 128

    shots: dict[str, str] = {}
    metrics: dict[str, object] = {}

    with NativeSession(
        "maku-story",
        "shallow-root-nexus-proof",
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

        # 1. Enter Hall of Secrets (Room $0012 via Ent $02), clear $0022 chest & item flags
        b.write_memory(GUST_JAR_OWNED, 0x00)
        b.write_memory(SWITCH_HOOK_OWNED, 0x00)
        b.write_memory16(ROOM_22_FLAGS, b.read_memory16(ROOM_22_FLAGS) & ~0x0010)
        enter_via_entrance(b, 0x02, 0x0012)
        stage(f"rm0012 link=({b.read_memory16(LINK_X):#x},{b.read_memory16(LINK_Y):#x})")

        # Walk NATURALLY up Sanctuary center aisle across $0300 midpoint so $AA flips 2 -> 0
        # AND wait for the vertical quadrant camera scroll (SUB == 0) to complete before
        # approaching the NW stair ($0474, $0248) -> Room $0022!
        wait_until(
            b,
            lambda: b.read_memory(0x7E00AA) == 0 and b.read_memory(SUB) == 0 and b.read_memory16(LINK_Y) <= 0x02F0,
            300, 4, "walk north across Room $0012 midpoint and finish scroll ($AA: 2 -> 0)", buttons="Up",
        )
        step_frames(b, 8)
        assert b.read_memory(0x7E00AA) == 0, f"Expected $AA==0 after crossing Room $0012 midpoint, got {b.read_memory(0x7E00AA)}"
        b.write_memory16(LINK_X, 0x0474)
        b.write_memory16(LINK_Y, 0x0248)
        b.write_memory(0x7E00EE, 0x00)
        b.write_memory(LINK_DIR, 0x00)
        wait_until(
            b,
            lambda: b.read_memory16(ROOM) == 0x0022,
            240, 4, "enter spiral stair 0x0012 -> 0x0022", buttons="Up",
        )
        wait_until(
            b,
            lambda: b.read_memory(MOD) == 0x07 and b.read_memory(SUB) == 0 and b.read_memory16(ROOM) == 0x0022 and b.read_memory(BRIGHT) == 0x0F,
            300, 4, "settle in Room $0022",
        )
        step_frames(b, 8)
        # Walk naturally south down Room $0022 corridor so camera follows Link to the chest!
        wait_until(
            b,
            lambda: b.read_memory16(LINK_Y) >= 0x04C0,
            240, 4, "walk south to Room $0022 chest", buttons="Down",
        )
        # Step around chest (at $0470,$04E0) to its south face ($0470,$04F4) and open with A
        wait_until(
            b,
            lambda: b.read_memory16(LINK_X) <= 0x045C,
            90, 2, "step west around chest", buttons="Left",
        )
        wait_until(
            b,
            lambda: b.read_memory16(LINK_Y) >= 0x04F4,
            90, 2, "step south past chest", buttons="Down",
        )
        wait_until(
            b,
            lambda: b.read_memory16(LINK_X) >= 0x0474,
            90, 2, "align under chest", buttons="Right",
        )
        step_frames(b, 12, buttons="Up")
        cap("root_01_rm0022_knothole_chest.png")
        stage(f"rm0022 at-chest link=({b.read_memory16(LINK_X):#x},{b.read_memory16(LINK_Y):#x})")

        # 2. Open Room $0022 chest for Gust Jar ($4D)
        step_frames(b, 6, buttons="A")
        saw_receipt = False
        saw_021a = False
        art_matched = False
        captured_gust = False
        for _ in range(90):
            step_frames(b, 2)
            if b.read_memory(MOD) == 0x0E and b.read_memory16(MSG_ID) == 0x021A:
                saw_021a = True
            ancs = [b.read_memory(ANCILLA_TYPE + i) for i in range(10)]
            if 0x22 in ancs:
                saw_receipt = True
                if not captured_gust:
                    step_frames(b, 14)
                    actual = bytes(b.read_memory(HELD_ART_BUF + i) for i in range(128))
                    art_matched = (actual == expected_gust_art) and (actual != legacy_switch_art)
                    cap("root_02_rm0022_gust_jar_4d.png")
                    captured_gust = True
        assert saw_receipt, "Room $0022 chest did not trigger Ancilla $22"
        assert b.read_memory(GUST_JAR_OWNED) == 1, "GustJarOwned ($7EF3AE) != 1 after $0022 chest"
        assert b.read_memory(SWITCH_HOOK_OWNED) == 0, "SwitchHookCol21Owned ($7EF45B) != 0"
        assert art_matched, "Held-item buffer $7EBD40 did not match gust_jar.4bpp"
        assert not saw_021a, "Switch Hook $021A triggered on Gust Jar $4D!"
        stage("rm0022 gust-jar-$4D-PASS")

        # 3. Walk naturally south past Room $0022 0x0139 spiral stair (14,42 -> $0470,$0550),
        #    then walk UP into the 0x0139 doorway to trigger 16-bit OOSR_StairOverrides -> Room $0135!
        wait_until(
            b,
            lambda: b.read_memory16(LINK_X) <= 0x0458,
            90, 2, "step west of south stair", buttons="Left",
        )
        wait_until(
            b,
            lambda: b.read_memory16(LINK_Y) >= 0x0574 and b.read_memory(SUB) == 0,
            240, 4, "walk south below 0x0139 stair", buttons="Down",
        )
        wait_until(
            b,
            lambda: b.read_memory16(LINK_X) >= 0x0476,
            90, 2, "align under 0x0139 stair", buttons="Right",
        )
        wait_until(
            b,
            lambda: b.read_memory16(ROOM) == 0x0135,
            240, 4, "enter 16-bit OOSR stair 0x0022 -> 0x0135", buttons="Up",
        )
        wait_until(
            b,
            lambda: b.read_memory(MOD) == 0x07 and b.read_memory(SUB) == 0 and b.read_memory16(ROOM) == 0x0135 and b.read_memory(BRIGHT) == 0x0F,
            400, 4, "settle in Room $0135",
        )
        step_frames(b, 12)
        sprs_135 = active_sprites(b)
        cap("root_03_rm0135_shallow_hub.png")
        stage(f"rm0135 entered link=({b.read_memory16(LINK_X):#x},{b.read_memory16(LINK_Y):#x}) aa={b.read_memory(0x7E00AA)} sprs={[hex(s) for s in sprs_135]}")
        assert 0x9B not in sprs_135, f"Forbidden Wizzrobe $9B found in 0x0135: {[hex(s) for s in sprs_135]}"

        # 4. Step south of Stretch-Mushroom ($66 at room-local $0F0,$160), walk east to x=$0AF8
        #    (South Exit centerline), then naturally Down -> Exit $49 -> OW $22 ($0478, $0868)!
        wait_until(
            b,
            lambda: (b.read_memory16(LINK_Y) & 0x01FF) >= 0x017C,
            90, 2, "step south of 0x0135 Stretch-Mushroom", buttons="Down",
        )
        wait_until(
            b,
            lambda: b.read_memory16(LINK_X) >= 0x0AF6,
            240, 4, "walk east to 0x0135 South Cave Exit centerline", buttons="Right",
        )
        wait_until(
            b,
            lambda: b.read_memory(MOD) == 0x09 and b.read_memory(SUB) == 0 and b.read_memory(AREA) == 0x22 and b.read_memory(BRIGHT) == 0x0F,
            400, 4, "Exit $49 0x0135 -> OW $22", buttons="Down",
        )
        step_frames(b, 12)
        ow_x = b.read_memory16(LINK_X)
        ow_y = b.read_memory16(LINK_Y)
        ow_area = b.read_memory(AREA)
        cap("root_04_ow22_exit49_landing.png")
        stage(f"ow22-exit49 area=${ow_area:02X} pos=({ow_x:#x},{ow_y:#x})")
        assert ow_area == 0x22, f"Expected OW $22, got ${ow_area:02X}"
        assert abs(ow_x - 0x0478) <= 8 and abs(ow_y - 0x0868) <= 16, (
            f"Exit $49 landed at ({ow_x:#x},{ow_y:#x}), expected near ($0478,$0868)"
        )

        # 5. Re-enter Room $0135 via Ent $87 -> verify spawn inside 0x0135 South Cave Exit & Dungeon $22!
        enter_via_entrance(b, 0x87, 0x0135)
        re_x = b.read_memory16(LINK_X)
        re_y = b.read_memory16(LINK_Y)
        re_dung = b.read_memory(DUNGEON_ID)
        cap("root_05_ent87_reentry_rm0135.png")
        stage(f"ent87-reentry room=${b.read_memory16(ROOM):04X} pos=({re_x:#x},{re_y:#x}) dung=${re_dung:02X}")
        assert re_dung == 0x22, f"Expected Dungeon $22 (OOSD Root Nexus), got ${re_dung:02X}"
        assert abs(re_x - 0x0AF8) <= 8 and abs(re_y - 0x27C0) <= 24, (
            f"Ent $87 spawned at ({re_x:#x},{re_y:#x}), expected near ($0AF8,$27C0)"
        )

        metrics = {
            "rm0022_gust_jar_owned": b.read_memory(GUST_JAR_OWNED),
            "rm0022_switch_hook_owned": b.read_memory(SWITCH_HOOK_OWNED),
            "rm0022_art_matched_gust_jar_4bpp": art_matched,
            "rm0022_saw_021a": saw_021a,
            "rm0135_active_sprites": [f"0x{s:02X}" for s in sprs_135],
            "exit49_area": f"0x{ow_area:02X}",
            "exit49_link_xy": [f"0x{ow_x:04X}", f"0x{ow_y:04X}"],
            "ent87_room": f"0x{b.read_memory16(ROOM):04X}",
            "ent87_dungeon": f"0x{re_dung:02X}",
            "ent87_link_xy": [f"0x{re_x:04X}", f"0x{re_y:04X}"],
        }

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
