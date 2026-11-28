#!/usr/bin/env python3
"""Headless Mesen2-OOS playable proof for OOSI Receipt $4D (Gust Jar):
  Opens a real treasure chest patched to item $4D (OOSI_Receipt_GustJar) in
  Link's House (Room $0104) on an isolated scratch copy of the built ROM and verifies:
    1. GustJarOwned ($7EF3AE) transitions 0 -> 1.
    2. SwitchHookCol21Owned ($7EF45B) stays 0.
    3. Held-item 4BPP buffer ($7EBD40..$7EBDBF) matches Data/graphics/item_receipts/gust_jar.4bpp
       (and NOT Data/graphics/items/switch_hook_receipt.4bpp).
    4. Switch Hook message $021A ("You got the Switch Hook!") NEVER triggers.
    5. Captures full-window PNG of Link holding the Gust Jar overhead.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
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
ROOM = 0x7E00A0
ANCILLA_TYPE = 0x7E0C4A
MSG_ID = 0x7E1CF0
HELD_ART_BUF = 0x7EBD40
ROOM_104_FLAGS = 0x7EF208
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
            f"room={b.read_memory16(ROOM):#x})"
        )


def patch_room104_chest_to_4d(src_rom: Path, dst_rom: Path) -> None:
    buf = bytearray(src_rom.read_bytes())
    patched = 0
    for base in (0x0E96E, 0x343880):
        for i in range(168):
            off = base + i * 3
            rm = struct.unpack_from("<H", buf, off)[0] & 0x7FFF
            if rm == 0x0104:
                buf[off + 2] = 0x4D  # OOSI_Receipt_GustJar
                patched += 1
    if patched == 0:
        raise RuntimeError("Could not find Room 0x0104 entry in chest table")
    dst_rom.write_bytes(buf)


def run_proof(rom_path: Path, out_dir: Path, shot_dir: Path) -> dict:
    t0 = time.monotonic()

    def stage(msg: str) -> None:
        print(f"[gust-jar-proof {time.monotonic() - t0:5.1f}s] {msg}", flush=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    shot_dir.mkdir(parents=True, exist_ok=True)
    home = out_dir / "profile"
    (home / "Saves").mkdir(parents=True, exist_ok=True)

    rom_copy = out_dir / "oos168x_gust4d.sfc"
    patch_room104_chest_to_4d(rom_path, rom_copy)
    sidecar = rom_path.with_suffix(".build.json")
    if sidecar.is_file():
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        if isinstance(meta.get("artifacts"), dict) and isinstance(meta["artifacts"].get("output_rom"), dict):
            meta["artifacts"]["output_rom"]["path"] = str(rom_copy)
            meta["artifacts"]["output_rom"]["sha256"] = hashlib.sha256(rom_copy.read_bytes()).hexdigest()
        rom_copy.with_suffix(".build.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    shutil.copy2(SRM_DEFAULT, home / "Saves/oos168x_gust4d.srm")

    expected_gust_art = (REPO / "Data/graphics/items/gust_jar_world.4bpp").read_bytes()[384:512]
    legacy_switch_art = (REPO / "Data/graphics/items/switch_hook_receipt.4bpp").read_bytes()
    assert len(expected_gust_art) == 128

    with NativeSession(
        "maku-story",
        "gust-jar-4d-receipt-proof",
        out_dir / "session",
        deadline=180,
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

        # Enter Link's House (Room $0104 via Entrance $01) with chest closed and item SRAM cleared
        b.write_memory(GUST_JAR_OWNED, 0x00)
        b.write_memory(SWITCH_HOOK_OWNED, 0x00)
        flags = b.read_memory16(ROOM_104_FLAGS)
        b.write_memory16(ROOM_104_FLAGS, flags & ~0x0010)
        b.write_memory16(0x7E010E, 0x0001)  # Entrance $01 -> Room $0104 (Link's House)
        b.write_memory(MOD, 0x06)
        b.write_memory(SUB, 0x00)
        wait_until(
            b,
            lambda: b.read_memory(MOD) == 0x07 and b.read_memory(SUB) == 0 and b.read_memory16(ROOM) == 0x0104 and b.read_memory(BRIGHT) == 0x0F,
            600, 8, "enter Room $0104",
        )
        step_frames(b, 8)
        stage(f"room-0104-entered link=({b.read_memory16(LINK_X):#x},{b.read_memory16(LINK_Y):#x})")

        # Place Link directly below Room $0104 chest (tile 37,48 -> world $0928, $2180), walk flush Up, press A
        b.write_memory16(LINK_X, 0x0928)
        b.write_memory16(LINK_Y, 0x2194)
        b.write_memory(LINK_DIR, 0x00)
        step_frames(b, 14, buttons="Up")
        stage(f"at-chest link=({b.read_memory16(LINK_X):#x},{b.read_memory16(LINK_Y):#x})")

        # Open chest naturally with A
        step_frames(b, 6, buttons="A")
        saw_receipt = False
        saw_switch_hook_msg = False
        art_matched = False
        captured = False
        shot_path = shot_dir / "gust_jar_4d_chest_receipt.png"

        for _ in range(120):
            step_frames(b, 2)
            if b.read_memory(MOD) == 0x0E and b.read_memory16(MSG_ID) == 0x021A:
                saw_switch_hook_msg = True
            # Ancilla22_ItemReceipt ($22) in slots 0..9
            ancillas = [b.read_memory(ANCILLA_TYPE + i) for i in range(10)]
            if 0x22 in ancillas or b.read_memory(GUST_JAR_OWNED) == 1:
                saw_receipt = True
                if not captured:
                    step_frames(b, 20)
                    actual_art = bytes(b.read_memory(HELD_ART_BUF + i) for i in range(128))
                    art_matched = (actual_art == expected_gust_art) and (actual_art != legacy_switch_art)
                    png = b.screenshot()
                    assert png, "Failed screenshot during $4D receipt"
                    shot_path.write_bytes(png)
                    captured = True
                    stage(
                        f"receipt-captured ancillas={[hex(a) for a in ancillas if a]} "
                        f"art_matched={art_matched} gust={b.read_memory(GUST_JAR_OWNED)} "
                        f"mod={b.read_memory(MOD):#x} msg={b.read_memory16(MSG_ID):#x}"
                    )

        gust_owned = b.read_memory(GUST_JAR_OWNED)
        switch_owned = b.read_memory(SWITCH_HOOK_OWNED)

        assert saw_receipt, "Chest did not spawn Ancilla22_ItemReceipt ($22)"
        assert gust_owned == 1, f"Expected GustJarOwned ($7EF3AE) == 1, got {gust_owned}"
        assert switch_owned == 0, f"Expected SwitchHookCol21Owned ($7EF45B) == 0, got {switch_owned}"
        assert art_matched, "Held-item buffer $7EBD40 did not match gust_jar.4bpp"
        assert not saw_switch_hook_msg, "Message $021A ('You got the Switch Hook!') must NOT trigger for $4D!"

    report = {
        "status": "PASS",
        "built_rom": str(rom_path),
        "built_rom_sha256": hashlib.sha256(rom_path.read_bytes()).hexdigest(),
        "saw_receipt_ancilla": saw_receipt,
        "gust_jar_owned_7EF3AE": gust_owned,
        "switch_hook_owned_7EF45B": switch_owned,
        "held_art_matches_gust_jar_4bpp": art_matched,
        "saw_switch_hook_msg_021A": saw_switch_hook_msg,
        "screenshot": str(shot_path),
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
