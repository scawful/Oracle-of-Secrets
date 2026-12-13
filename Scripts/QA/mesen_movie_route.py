#!/usr/bin/env python3
"""Turn a Mesen2 movie (.mmo) of a human playing Oracle into a replayable route.

Record in a test Mesen (never oos-rc-play): load the build and a save, then
Tools -> Movies -> Record with "Start with save data". Mesen power-cycles and
stores the battery save (Battery*.srm) and one input line per frame
(Input.txt, "|ABXYLRSTUDLR" with '.' for released) in the zip.

This tool:
1. reads the movie and writes route.json (ROM SHA1, battery save, inputs as
   run-length [buttons, frames] pairs);
2. with --replay-rom, replays it in LakeSnes from power-on with the stored
   save, and keeps a checkpoint (savestate, screenshot, position) at every
   room or area change. Those checkpoints are starting points for the
   campaign tester's exploration along the human route.

A movie recorded "from current state" holds only a Mesen savestate, which
LakeSnes cannot load; it is refused. Offline; writes only --out.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

MESEN_KEYS = "ABXYLRSTUDLR"
# The last four characters are U D L R; 'L'/'R' also name the shoulder
# buttons, so decode by position, not by letter.
POSITION_TOKENS = ["A", "B", "X", "Y", "L", "R", "SELECT", "START", "UP", "DOWN", "LEFT", "RIGHT"]


def decode_line(line: str) -> tuple[str, ...]:
    """First controller port of one Input.txt line -> pressed button tokens."""
    ports = line.strip().split("|")
    port = next((p for p in ports[1:] if len(p) >= len(MESEN_KEYS)), "")
    port = port[-len(MESEN_KEYS):] if port else ""
    return tuple(tok for ch, tok in zip(port, POSITION_TOKENS) if ch != ".")


def read_movie(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        settings = {}
        if "GameSettings.txt" in names:
            for line in z.read("GameSettings.txt").decode("utf-8", "replace").splitlines():
                if " " in line:
                    k, v = line.split(" ", 1)
                    settings[k] = v.strip()
        battery = next((n for n in names if n.startswith("Battery")), None)
        sram = z.read(battery) if battery else None
        if "Input.txt" not in names:
            raise ValueError("movie has no Input.txt")
        lines = [l for l in z.read("Input.txt").decode("ascii", "replace").splitlines() if l.startswith("|")]
        has_state = "SaveState.mss" in names
    if has_state and sram is None:
        raise ValueError("movie was recorded from the current state (Mesen savestate only); "
                         "record with 'Start with save data' instead")
    runs: list[list] = []
    for line in lines:
        buttons = decode_line(line)
        if runs and tuple(runs[-1][0]) == buttons:
            runs[-1][1] += 1
        else:
            runs.append([list(buttons), 1])
    return {"settings": settings, "battery_file": battery, "sram": sram, "frames": len(lines),
            "runs": runs, "has_mesen_savestate": has_state}


def replay(rom_path: Path, movie: dict, out: Path, every: int) -> dict:
    import lakesnes_gauntlet as g

    rom = rom_path.read_bytes()
    sha1 = hashlib.sha1(rom).hexdigest().upper()
    want = (movie["settings"].get("PatchedRomSHA1") or movie["settings"].get("SHA1") or "").upper()
    rt = g.LakeSnesRuntime(rom)
    cps, last_key, frame = [], None, 0
    (out / "checkpoints").mkdir(parents=True, exist_ok=True)
    try:
        if movie["sram"]:
            if not rt.load_sram(movie["sram"]):
                raise RuntimeError(
                    "emulator rejected movie battery SRAM "
                    f"(load_sram returned False, size={len(movie['sram'])})"
                )
        rt.reset(hard=True)
        for buttons, count in movie["runs"]:
            for _ in range(count):
                rt.step(1, buttons)
                frame += 1
                module = rt.u8(g.WRAM_MODULE)
                indoors = rt.u8(g.WRAM_INDOORS)
                place = rt.u16(g.WRAM_ROOM) if indoors else rt.u16(0x7E008A)
                key = (indoors, place)
                settled = module in (0x07, 0x09) and rt.u8(g.WRAM_SUB) == 0 and rt.u8(g.WRAM_BRIGHT) == 0x0F
                if settled and (key != last_key or (every and frame % every == 0)):
                    last_key = key
                    name = f"{len(cps):04d}_f{frame}_{'room' if indoors else 'area'}{place:03X}"
                    (out / "checkpoints" / f"{name}.state").write_bytes(rt.save_state())
                    rt.save_screenshot(out / "checkpoints" / f"{name}.png")
                    cps.append({"frame": frame, "indoors": bool(indoors), "place": f"0x{place:03X}",
                                "x": rt.u16(g.WRAM_LINK_X), "y": rt.u16(g.WRAM_LINK_Y),
                                "state": f"checkpoints/{name}.state", "screenshot": f"checkpoints/{name}.png"})
    finally:
        rt.close()
    return {"rom": str(rom_path), "rom_sha1": sha1, "movie_sha1": want,
            "rom_matches_movie": (not want) or want == sha1, "frames_replayed": frame,
            "checkpoints": cps}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("movie", type=Path, help="Mesen2 .mmo recorded with 'Start with save data'")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--replay-rom", type=Path, help="Replay in LakeSnes on this ROM and keep checkpoints")
    ap.add_argument("--every", type=int, default=0, help="Also checkpoint every N frames (0 = room/area changes only)")
    args = ap.parse_args(argv)

    movie = read_movie(args.movie)
    args.out.mkdir(parents=True, exist_ok=True)
    if movie["sram"]:
        (args.out / "start.srm").write_bytes(movie["sram"])
    route = {
        "movie": str(args.movie), "movie_sha256": hashlib.sha256(args.movie.read_bytes()).hexdigest(),
        "settings": movie["settings"], "frames": movie["frames"], "start_srm": "start.srm" if movie["sram"] else None,
        "has_mesen_savestate": movie["has_mesen_savestate"], "inputs": movie["runs"],
    }
    if args.replay_rom:
        route["replay"] = replay(args.replay_rom, movie, args.out, args.every)
    (args.out / "route.json").write_text(json.dumps(route, indent=1) + "\n")
    r = route.get("replay", {})
    print(f"frames={movie['frames']} runs={len(movie['runs'])} save={'yes' if movie['sram'] else 'no'}"
          + (f" replayed={r['frames_replayed']} checkpoints={len(r['checkpoints'])} rom_match={r['rom_matches_movie']}" if r else ""))
    return 0 if (not r or r["rom_matches_movie"]) else 2


if __name__ == "__main__":
    sys.exit(main())
