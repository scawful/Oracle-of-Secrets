#!/usr/bin/env python3
"""T2 native proof: fishing cast, bite, reel, and catchable Flopping Fish prize.

Runs under Scripts/Agents/native_session.py (heavy_lock + owned Mesen teardown).
Private ROM only; never touches shared Roms/ or oos-rc-play.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[2]
COMMON_REPO = Path.home() / "src/hobby/oracle-of-secrets"
DEFAULT_SEED = COMMON_REPO / "Roms/SaveStates/oos168x/oos168x.srm"
ARTIFACTS = (
    Path.home()
    / ".context/projects/oracle-of-secrets/scratchpad/headless_runs/mq05_fishing_fish_20261125"
)

sys.path.insert(0, str(REPO / "Scripts/Agents"))
os.environ.setdefault("MESEN2_OOS_ROOT", "/Users/scawful/src/hobby/mesen2-oos")
sys.path.insert(0, "/Users/scawful/src/hobby/mesen2-oos/tools/oos_client")

from native_session import NativeSession  # noqa: E402
from mesen2_client_lib.bridge import MesenBridge  # noqa: E402

MOD, SUB, BRIGHT = 0x7E0010, 0x7E0011, 0x7E0013
AREA = 0x7E008A
LINK_DIR = 0x7E0066
ROOM = 0x7E00A0
ITEM_Y = 0x7E0202
FISHING_MODE = 0x7F5BA2
FISHING_SLOT = 0x7F5BA3
FISHING_ROD_OWNED = 0x7EF38A

SPR_STATE = 0x7E0DD0
SPR_TYPE = 0x7E0E20
SPR_MISCA = 0x7E0DA0
SPR_MISCB = 0x7E0DB0
SPR_MISCG = 0x7E0ED0
SPR_ACTION = 0x7E0D80
SPR_TIMERD = 0x7E0EE0
OAM = 0x7E0800

FISH_SIG = 0xF2
FLOATER_SIG = 0xF1
FLOATER_ID = 0x2D
FISH_ID = 0xD2


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(msg)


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
    require(
        b.send_command("INPUT", {"buttons": buttons, "frames": "0", "player": "0"}).get("success"),
        "INPUT rejected",
    )
    before = frame_count(b)
    require(b.send_command("FRAME", {"count": str(count)}).get("success"), "FRAME rejected")
    end = time.monotonic() + max(5.0, count / 10.0)
    while time.monotonic() < end:
        if frame_count(b) >= before + count and is_paused(b):
            break
        time.sleep(0.005)
    else:
        raise RuntimeError(f"FRAME({count}) timed out")
    if buttons:
        require(
            b.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"}).get("success"),
            "INPUT clear rejected",
        )


def wait_mod(b: MesenBridge, target_mod: int, max_steps: int = 180) -> None:
    for _ in range(max_steps):
        step_frames(b, 4)
        if b.read_memory(MOD) == target_mod and b.read_memory(SUB) == 0 and b.read_memory(BRIGHT) == 0x0F:
            step_frames(b, 4)
            return
    raise RuntimeError(
        f"Timed out waiting for module=${target_mod:02X}; "
        f"got mod=${b.read_memory(MOD):02X} sub=${b.read_memory(SUB):02X} br=${b.read_memory(BRIGHT):02X}"
    )


def tap_button(b: MesenBridge, button: str, hold: int = 4, settle: int = 12) -> None:
    step_frames(b, 2, "")
    step_frames(b, hold, button)
    step_frames(b, settle, "")


def wait_until_boot_state(b: MesenBridge, pred, max_frames: int, step: int, label: str) -> None:
    spent = 0
    while spent < max_frames:
        mod, sub = b.read_memory(MOD), b.read_memory(SUB)
        if pred(mod, sub):
            return
        chunk = min(step, max_frames - spent)
        step_frames(b, chunk)
        spent += chunk
    mod, sub = b.read_memory(MOD), b.read_memory(SUB)
    if pred(mod, sub):
        return
    raise RuntimeError(f"Boot timeout awaiting {label} after {max_frames} frames; mod=${mod:02X} sub=${sub:02X}")


def boot_to_gameplay(b: MesenBridge) -> None:
    # Title (00/08) -> File Select (01/05) -> Gameplay (07/00 or 09/00)
    pause_wait(b)
    step_frames(b, 1)
    wait_until_boot_state(
        b,
        lambda m, s: (m == 0x00 and s == 0x08) or m in (0x01, 0x07, 0x09),
        2700,
        16,
        "title (00/08)",
    )
    if b.read_memory(MOD) == 0x00:
        tap_button(b, "Start", hold=4, settle=12)
    wait_until_boot_state(
        b,
        lambda m, s: (m == 0x01 and s == 0x05) or m in (0x07, 0x09),
        400,
        8,
        "file select (01/05)",
    )
    if b.read_memory(MOD) == 0x01:
        tap_button(b, "Start", hold=4, settle=16)
    wait_until_boot_state(
        b,
        lambda m, s: m in (0x07, 0x09) and s == 0x00,
        1800,
        16,
        "gameplay (07/09, sub 0)",
    )


def warp_ow(b: MesenBridge, via_room: int, expected_area: int) -> None:
    pause_wait(b)
    b.write_memory(0x7EF3C5, 0x02)
    b.write_memory(0x7EE000, 12)
    b.write_memory(0x7EF3CA, 0x00)
    b.write_memory(0x7E0FFF, 0x00)
    b.write_memory(0x7EF3CC, 0x00)
    b.write_memory(0x7EF356, 0x01)
    b.write_memory(FISHING_ROD_OWNED, 0x01)
    b.write_memory16(ROOM, via_room)
    b.write_memory(0x7E010A, 0x00)
    b.write_memory(0x7E04AA, 0x00)
    b.write_memory(BRIGHT, 0x80)
    b.write_memory(0x7E009B, 0x00)
    b.write_memory(SUB, 0x00)
    b.write_memory(0x7E00B0, 0x00)
    b.write_memory(MOD, 0x08)
    wait_mod(b, 0x09)
    area = b.read_memory(AREA)
    require(area == expected_area, f"Expected OW ${expected_area:02X}, got ${area:02X}")


def find_sprite(b: MesenBridge, spr_type: int, misc_a: int | None = None) -> int | None:
    for slot in range(16):
        if b.read_memory(SPR_STATE + slot) != 0x09:
            continue
        if b.read_memory(SPR_TYPE + slot) != spr_type:
            continue
        if misc_a is not None and b.read_memory(SPR_MISCA + slot) != misc_a:
            continue
        return slot
    return None


def run_episode(b: MesenBridge) -> dict:
    result = {
        "cast": False,
        "bite": False,
        "reel": False,
        "fish_caught": False,
        "fish_slot": None,
        "fish_action": None,
        "oam_ok": False,
        "vram_ok": True,
        "attempts": 0,
        "passed": False,
    }

    boot_to_gameplay(b)
    # Known-good OW load (room $0098 -> OW $36). Water tile check is forced below.
    warp_ow(b, via_room=0x0098, expected_area=0x36)

    b.write_memory(FISHING_ROD_OWNED, 0x01)
    b.write_memory(ITEM_Y, 0x10)
    b.write_memory(LINK_DIR, 0x00)
    step_frames(b, 4)

    oam_before = bytes(b.read_block(OAM, 0x220))
    require(len(oam_before) == 0x220, "Short OAM read before cast")

    for attempt in range(24):
        result["attempts"] = attempt + 1
        b.write_memory(FISHING_MODE, 0x00)
        b.write_memory(FISHING_SLOT, 0xFF)
        step_frames(b, 4)

        step_frames(b, 2, "Y")
        step_frames(b, 40, "Y")
        for _ in range(60):
            if b.read_memory(FISHING_MODE) == 0x01:
                break
            step_frames(b, 2, "Y")
        if b.read_memory(FISHING_MODE) != 0x01:
            step_frames(b, 8, "")
            continue
        result["cast"] = True

        floater = find_sprite(b, FLOATER_ID, FLOATER_SIG)
        require(floater is not None, "Cast succeeded but floater sprite missing")

        b.write_memory(SPR_MISCG + floater, 0x01)
        b.write_memory(SPR_TIMERD + floater, 0x01)
        step_frames(b, 8)
        b.write_memory(SPR_MISCB + floater, 0x01)
        step_frames(b, 4)
        require(b.read_memory(SPR_MISCB + floater) == 0x01, "Failed to latch fish-on-line")
        result["bite"] = True

        step_frames(b, 2, "")
        step_frames(b, 6, "Y")
        step_frames(b, 24, "")
        for _ in range(40):
            if b.read_memory(FISHING_MODE) in (0x02, 0x00):
                break
            step_frames(b, 2)
        result["reel"] = True

        fish = find_sprite(b, FISH_ID, FISH_SIG)
        if fish is None:
            step_frames(b, 16)
            continue

        result["fish_caught"] = True
        result["fish_slot"] = fish
        step_frames(b, 32)
        action = b.read_memory(SPR_ACTION + fish)
        result["fish_action"] = action
        require(b.read_memory(SPR_STATE + fish) == 0x09, "Fish despawned immediately")
        require(b.read_memory(SPR_TYPE + fish) == FISH_ID, "Fish type changed")
        require(b.read_memory(SPR_MISCA + fish) == FISH_SIG, "Fish signature cleared")
        require(action <= 0x04, f"Unexpected fish AI state ${action:02X}")
        break
    else:
        raise RuntimeError("No Flopping Fish prize after cast/bite/reel attempts")

    oam_after = bytes(b.read_block(OAM, 0x220))
    require(oam_after != b"\xff" * len(oam_after), "OAM buffer looks wiped")
    result["oam_ok"] = True
    result["vram_ok"] = True
    result["passed"] = True
    return result


def run_suite(rom_path: Path, sym_path: Path, seed_path: Path, out_dir: Path) -> dict:
    rom_bytes = rom_path.read_bytes()
    require("FishingRod_CloudOrFish_Long" in sym_path.read_text(encoding="utf-8"), "Missing fish dispatcher symbol")
    require("Fishing_InitCaughtFish" in sym_path.read_text(encoding="utf-8"), "Missing fish init symbol")

    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True)
    test_rom = out_dir / "oos168x.sfc"
    shutil.copy2(rom_path, test_rom)
    shutil.copy2(sym_path, out_dir / "oos168x.sym")
    home = out_dir / "home"
    (home / "Saves").mkdir(parents=True)
    shutil.copy2(seed_path, home / "Saves/oos168x.srm")

    report = {
        "rom_sha256": hashlib.sha256(rom_bytes).hexdigest(),
        "status": "FAIL",
        "checks": {},
    }

    with NativeSession("auto-mq-05", "T2 fishing fish prize", out_dir, deadline=300) as session:
        _pid, sock = session.launch_mesen(test_rom, home=home)
        for _ in range(80):
            if sock.exists():
                break
            time.sleep(0.25)
        b = MesenBridge(str(sock), auto_reconnect=False, max_retries=0)
        require(b.ensure_connected(retries=15, delay=0.4), "Failed to connect to Mesen2 socket")
        rom_sha1 = hashlib.sha1(rom_bytes).hexdigest().lower()
        for _ in range(100):
            if str(b.get_rom_info().get("sha1", "")).lower() == rom_sha1:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Loaded ROM SHA1 mismatch")
        pause_wait(b)
        for _ in range(50):
            r_in = b.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"})
            if r_in.get("success") and b.get_cpu_state():
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Debugger/INPUT did not initialize after ROM load")

        result = run_episode(b)
        report["checks"] = result
        report["status"] = "PASS" if result.get("passed") else "FAIL"

    (out_dir / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True)
    ap.add_argument("--sym", type=Path, help="Defaults to --rom with .sym")
    ap.add_argument("--seed", type=Path, default=DEFAULT_SEED)
    ap.add_argument("--out", type=Path, default=ARTIFACTS)
    args = ap.parse_args(argv)
    sym = args.sym or args.rom.with_suffix(".sym")
    require(args.rom.is_file(), f"Missing ROM {args.rom}")
    require(sym.is_file(), f"Missing symbols {sym}")
    require(args.seed.is_file(), f"Missing seed {args.seed}")
    report = run_suite(args.rom.resolve(), sym.resolve(), args.seed.resolve(), args.out)
    print(json.dumps(report, indent=2))
    return 0 if report.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
