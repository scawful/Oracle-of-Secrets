#!/usr/bin/env python3
"""Hash-keyed warm post-boot savestate cache for Mesen2-OOS headless proofs.

Avoids repeating the ~25-30s cold boot (Title -> File Select -> Gameplay) across
multiple proofs against the same assembled candidate ROM.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

DEFAULT_CACHE_DIR = Path.home() / "src/hobby/oracle-of-secrets-scratch/warm-boot-cache"

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parents[1] / "QA")
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard

MOD = 0x7E0010
SUB = 0x7E0011


def rom_cache_key(rom_path: Path) -> str:
    h = hashlib.sha256()
    with Path(rom_path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def warm_state_path(rom_path: Path, cache_dir: Path = DEFAULT_CACHE_DIR) -> Path:
    return Path(cache_dir) / f"{rom_cache_key(rom_path)}_gameplay.mss"


def _is_paused(bridge) -> bool:
    reply = bridge.send_command("STATE")
    if not reply.get("success"):
        return False
    data = reply.get("data", {})
    if isinstance(data, str):
        data = json.loads(data)
    return data.get("paused") is True


def _pause_wait(bridge, timeout: float = 5.0) -> None:
    if _is_paused(bridge):
        return
    bridge.pause()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if _is_paused(bridge):
            return
        time.sleep(0.01)
    raise RuntimeError("Timed out waiting for Mesen2 pause")


def _frame_count(bridge) -> int:
    val = bridge.get_rom_info().get("frameCount", 0)
    return int(val, 0) if isinstance(val, str) else int(val)


def _step_frames(bridge, count: int = 1, buttons: str = "") -> None:
    _pause_wait(bridge)
    r_in = bridge.send_command("INPUT", {"buttons": buttons, "frames": "0", "player": "0"})
    if not r_in.get("success"):
        raise RuntimeError(f"INPUT({buttons!r}) rejected: {r_in}")
    before = _frame_count(bridge)
    r_fr = bridge.send_command("FRAME", {"count": str(count)})
    if not r_fr.get("success"):
        raise RuntimeError(f"FRAME({count}) rejected: {r_fr}")
    end = time.monotonic() + max(8.0, count / 10.0)
    while time.monotonic() < end:
        if _frame_count(bridge) >= before + count and _is_paused(bridge):
            break
        time.sleep(0.005)
    else:
        raise RuntimeError(f"FRAME({count}) timed out at {_frame_count(bridge)}")
    if buttons:
        bridge.send_command("INPUT", {"buttons": "", "frames": "0", "player": "0"})


def _tap_button(bridge, button: str, hold: int = 4, release: int = 12) -> None:
    _step_frames(bridge, 2)
    _step_frames(bridge, hold, button)
    _step_frames(bridge, release)


def _wait_until(bridge, pred, max_frames: int, step: int, label: str) -> None:
    spent = 0
    while spent < max_frames:
        if pred():
            return
        chunk = min(step, max_frames - spent)
        _step_frames(bridge, chunk)
        spent += chunk
    if not pred():
        raise RuntimeError(
            f"Timed out waiting for {label} after {max_frames} frames "
            f"(mod={bridge.read_memory(MOD):02X}, sub={bridge.read_memory(SUB):02X})"
        )


def _boot_to_gameplay(bridge) -> None:
    _pause_wait(bridge)
    _wait_until(
        bridge,
        lambda: (bridge.read_memory(MOD) == 0 and bridge.read_memory(SUB) == 8)
        or bridge.read_memory(MOD) in (1, 7, 9),
        2700,
        16,
        "title",
    )
    if bridge.read_memory(MOD) == 0:
        _tap_button(bridge, "Start", 4, 12)
    _wait_until(
        bridge,
        lambda: (bridge.read_memory(MOD) == 1 and bridge.read_memory(SUB) == 5)
        or bridge.read_memory(MOD) in (7, 9),
        400,
        8,
        "file select",
    )
    for _ in range(3):
        if bridge.read_memory(MOD) != 1:
            break
        _tap_button(bridge, "Start", 4, 16)
    _wait_until(
        bridge,
        lambda: bridge.read_memory(MOD) in (7, 9) and bridge.read_memory(SUB) == 0,
        1800,
        16,
        "gameplay",
    )


def ensure_warm_boot_state(
    bridge,
    rom_path: Path,
    *,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    force_rebuild: bool = False,
) -> Path:
    """Load or build+cache a post-boot gameplay savestate keyed by ROM SHA-256."""
    cache_root = Path(cache_dir)
    cache_root.mkdir(parents=True, exist_ok=True)
    target = warm_state_path(Path(rom_path), cache_root)

    if not force_rebuild and target.is_file() and target.stat().st_size > 0:
        savestate_guard.require_matching_savestate(target, rom_path=Path(rom_path))
        if not bridge.load_state(path=str(target), allow_external=True):
            raise RuntimeError(f"Failed loading warm boot state: {target}")
        return target

    _boot_to_gameplay(bridge)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.tmp-", dir=str(cache_root))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        if not bridge.save_state(path=str(tmp_path), allow_external=True):
            raise RuntimeError(f"Failed saving warm boot state: {tmp_path}")
        if not tmp_path.is_file() or tmp_path.stat().st_size <= 0:
            raise RuntimeError(f"Warm boot save produced empty file: {tmp_path}")
        os.replace(tmp_path, target)
        savestate_guard.stamp_savestate_sidecar(target, rom_path=Path(rom_path))
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return target


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="ROM path to key against")
    ap.add_argument("--socket", default=os.environ.get("MESEN2_SOCKET_PATH", ""), help="Mesen2 socket path")
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--print-path", action="store_true", help="Only print the computed cache path")
    args = ap.parse_args(argv)

    if args.print_path:
        print(warm_state_path(args.rom.expanduser().resolve(), args.cache_dir.expanduser()))
        return 0
    if not args.socket:
        raise SystemExit("--socket or MESEN2_SOCKET_PATH required unless --print-path is set")

    mesen_root = Path(os.environ.get("MESEN2_OOS_ROOT") or Path(__file__).resolve().parents[3] / "mesen2-oos")
    sys.path.insert(0, str(mesen_root / "tools/oos_client"))
    from mesen2_client_lib.bridge import MesenBridge  # noqa: E402

    bridge = MesenBridge(args.socket, auto_reconnect=False, max_retries=0)
    if not bridge.ensure_connected(retries=15, delay=0.4):
        raise SystemExit(f"Could not connect to Mesen2 socket: {args.socket}")
    state_file = ensure_warm_boot_state(
        bridge,
        args.rom.expanduser().resolve(),
        cache_dir=args.cache_dir.expanduser(),
        force_rebuild=args.rebuild,
    )
    print(str(state_file))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
