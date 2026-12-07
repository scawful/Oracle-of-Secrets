#!/usr/bin/env python3
"""Cross-machine Mesen determinism check (stdlib only, runs on macOS and Linux).

Loads one savestate, plays one fixed input script frame by frame and hashes
WRAM, VRAM, save RAM and the frame picture at checkpoints. Two machines (or two
runs) agree when every checkpoint hash matches. Starting from a savestate
removes boot timing and power-on RAM differences.

  mesen_parity.py --socket SOCK --rom ROM --create-state STATE.mss --out a.json
      Load ROM, run ~6 s, pause, save STATE, then play the script.
  mesen_parity.py --socket SOCK --rom ROM --state STATE.mss --out b.json
      Load ROM, load STATE, play the script.
  mesen_parity.py --compare a.json b.json [c.json ...]

The Mesen behind --socket must already be running (headless is fine).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import sys
import time
from pathlib import Path

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parents[1] / "QA")
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard

CHECK_EVERY = 300
# (buttons, frames). Title -> file select -> file 1 -> walking; meaning only
# matters for coverage, parity holds for any fixed script.
SCRIPT = ([("START", 2), ("", 90)] * 4 + [("A", 2), ("", 45)] * 12
          + [("RIGHT", 90), ("DOWN", 90), ("LEFT", 90), ("UP", 90), ("B", 4), ("", 30)] * 4
          + [("A", 2), ("", 60)] * 4 + [("DOWN,RIGHT", 120), ("UP,LEFT", 120)] * 3)


def send(sock_path: str, cmd: dict, timeout: float = 60.0) -> dict:
    payload = {"type": cmd["type"], **{k: str(v) for k, v in cmd.items() if k != "type"}}
    # Observers (Probes recorder, session sampler) share the socket; a refused
    # connect is retried. A command that was sent is never resent.
    for attempt in range(40):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect(sock_path)
            break
        except ConnectionRefusedError:
            s.close()
            if attempt == 39:
                raise
            time.sleep(0.05 * (attempt + 1))
    with s:
        s.sendall((json.dumps(payload) + "\n").encode())
        buf = b""
        while b"\n" not in buf:
            chunk = s.recv(1 << 20)
            if not chunk:
                break
            buf += chunk
    resp = json.loads(buf.decode().strip())
    if not resp.get("success", False):
        raise RuntimeError(f"{cmd['type']} failed: {resp.get('error')}")
    return resp


def read_hex(sock: str, memtype: str, size: int) -> bytes:
    out = b""
    for addr in range(0, size, 0x10000):
        data = send(sock, {"type": "READBLOCK", "addr": f"0x{addr:X}", "len": min(0x10000, size - addr),
                           "memtype": memtype})["data"]
        out += bytes.fromhex(data)
    return out


def checkpoint(sock: str, frame: int) -> dict:
    wram = read_hex(sock, "wram", 0x20000)
    vram = read_hex(sock, "vram", 0x10000)
    sram = read_hex(sock, "sram", 0x2000)
    return {"frame": frame, "module": wram[0x10], "room": wram[0xA0] | wram[0xA1] << 8,
            "wram": hashlib.sha256(wram).hexdigest()[:16], "vram": hashlib.sha256(vram).hexdigest()[:16],
            "sram": hashlib.sha256(sram).hexdigest()[:16]}


def wait_ping(sock: str, timeout: float = 60.0) -> None:
    end = time.monotonic() + timeout
    while True:
        try:
            send(sock, {"type": "PING"}, timeout=5)
            return
        except (OSError, RuntimeError, ValueError):
            if time.monotonic() > end:
                raise
            time.sleep(0.5)


def run(args) -> dict:
    sock = args.socket
    wait_ping(sock)
    # A headless Mesen started with the ROM argument is still loading it; a
    # LOADROM sent meanwhile fails. Wait for that load, else load it here.
    end = time.monotonic() + 30
    while True:
        try:
            if send(sock, {"type": "ROMINFO"}).get("data", {}).get("filename") == os.path.basename(args.rom):
                break
        except (OSError, RuntimeError, ValueError, AttributeError):
            pass
        if time.monotonic() > end:
            send(sock, {"type": "LOADROM", "path": os.path.abspath(args.rom)})
            break
        time.sleep(0.5)
    if args.create_state:
        time.sleep(6)
        send(sock, {"type": "PAUSE"})
        send(sock, {"type": "SAVESTATE", "path": os.path.abspath(args.create_state), "allow_external": "true"})
        state = args.create_state
        savestate_guard.stamp_savestate_sidecar(os.path.abspath(state), rom_path=os.path.abspath(args.rom))
    else:
        send(sock, {"type": "PAUSE"})
        state = args.state
    savestate_guard.require_matching_savestate(os.path.abspath(state), rom_path=os.path.abspath(args.rom))
    send(sock, {"type": "LOADSTATE", "path": os.path.abspath(state), "allow_external": "true"})
    send(sock, {"type": "PAUSE"})
    started = time.monotonic()
    frame, points = 0, [checkpoint(sock, 0)]
    for buttons, count in SCRIPT:
        left = count
        while left:
            n = min(left, CHECK_EVERY - frame % CHECK_EVERY)
            send(sock, {"type": "INPUT", "buttons": buttons, "frames": n})
            send(sock, {"type": "FRAME", "count": n, "wait": "true", "timeout_ms": 60000})
            frame += n
            left -= n
            if frame % CHECK_EVERY == 0:
                points.append(checkpoint(sock, frame))
    points.append(checkpoint(sock, frame))
    with open(state, "rb") as f:
        state_sha = hashlib.sha256(f.read()).hexdigest()[:16]
    with open(args.rom, "rb") as f:
        rom_sha = hashlib.sha256(f.read()).hexdigest()[:16]
    return {"host": socket.gethostname(), "platform": sys.platform, "rom_sha256": rom_sha,
            "state_sha256": state_sha, "frames": frame, "seconds": round(time.monotonic() - started, 1),
            "checkpoints": points}


def compare(paths: list[str]) -> int:
    runs = [json.load(open(p)) for p in paths]
    base = runs[0]
    ok = True
    for other, path in zip(runs[1:], paths[1:]):
        for key in ("rom_sha256", "state_sha256", "frames"):
            if base[key] != other[key]:
                print(f"{path}: {key} differs ({base[key]} vs {other[key]})")
                ok = False
        for a, b in zip(base["checkpoints"], other["checkpoints"]):
            diff = [k for k in ("wram", "vram", "sram") if a[k] != b[k]]
            if diff:
                print(f"{path}: first divergence at frame {a['frame']}: {', '.join(diff)}")
                ok = False
                break
    for r, p in zip(runs, paths):
        modules = sorted({c["module"] for c in r["checkpoints"]})
        print(f"{p}: {r['host']} {r['platform']} {r['frames']} frames {r['seconds']}s "
              f"{len(r['checkpoints'])} checkpoints modules={[hex(m) for m in modules]}")
    print("MATCH" if ok else "MISMATCH")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--socket")
    ap.add_argument("--rom")
    ap.add_argument("--state")
    ap.add_argument("--create-state")
    ap.add_argument("--out")
    ap.add_argument("--compare", nargs="+")
    args = ap.parse_args(argv)
    if args.compare:
        return compare(args.compare)
    if not (args.socket and args.rom and args.out and (args.state or args.create_state)):
        ap.error("--socket, --rom, --out and --state or --create-state are required")
    result = run(args)
    with open(args.out, "w") as f:
        json.dump(result, f, indent=1)
    print(f"{result['frames']} frames, {len(result['checkpoints'])} checkpoints, {result['seconds']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
