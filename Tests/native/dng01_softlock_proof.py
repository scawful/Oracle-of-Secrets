#!/usr/bin/env python3
"""T2 native softlock proofs for DNG-01 P0 rooms (AF/BF pits, $0109, $0073, $0032).

Uses the same Mesen client + entrance/stair poke pattern as Tests/native/dungeon_smoke.py.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts" / "Agents"))
from native_session import NativeSession  # noqa: E402

OWNER = "auto-dng-01"
SCRATCH = Path.home() / "src/hobby/oracle-of-secrets-scratch"
DEFAULT_SEED = SCRATCH / "claude-d8-boss-20261116/fixture.srm"
COMMON_SRM = Path.home() / "src/hobby/oracle-of-secrets/Roms/SaveStates/oos168x/oos168x.srm"

# WRAM mirrors (same map as dungeon_smoke, plus pit-fall state)
M = dict(
    module=0x7E0010,
    sub=0x7E0011,
    indoors=0x7E001B,
    bright=0x7E0013,
    frame=0x7E001A,
    room=0x7E00A0,
    prev_room=0x7E00A2,
    quadrant=0x7E00A9,
    area=0x7E008A,
    subsub=0x7E00B0,
    dungeon=0x7E040C,
    entrance=0x7E010E,
    cont=0x7E010A,
    respawn=0x7E04AA,
    hdma=0x7E009B,
    world=0x7EF3CA,
    world_flag=0x7E0FFF,
    follower=0x7EF3CC,
    link_x=0x7E0022,
    link_y=0x7E0020,
    slip=0x7E005B,
    linkdo=0x7E005D,
    hearts=0x7EF36D,
)


class Client:
    def __init__(self, socket: Path):
        self.socket = socket
        self.env = dict(os.environ)
        if not (REPO.parent / "mesen2-oos").is_dir():
            self.env.setdefault("MESEN2_OOS_ROOT", str(Path.home() / "src/hobby/mesen2-oos"))

    def __call__(self, *args: str) -> str:
        return subprocess.run(
            [sys.executable, str(REPO / "Scripts/Mesen2/mesen2_client.py"), "--socket", str(self.socket), *args],
            capture_output=True,
            text=True,
            env=self.env,
            timeout=60,
        ).stdout

    def read(self, addr: int, n: int = 1) -> bytes:
        out = self("mem-read", hex(addr), "--len", str(n))
        return bytes.fromhex(
            "".join(l.split(":", 1)[1] for l in out.strip().splitlines() if ":" in l).replace(" ", "")
        )

    def b(self, addr: int) -> int:
        return self.read(addr)[0]

    def w16(self, addr: int) -> int:
        data = self.read(addr, 2)
        return data[0] | data[1] << 8

    def poke(self, pairs) -> None:
        for addr, value in pairs:
            self("mem-write", hex(addr), value if isinstance(value, str) else f"{value:02X}")

    def state(self) -> dict:
        return dict(
            module=self.b(M["module"]),
            sub=self.b(M["sub"]),
            room=self.w16(M["room"]),
            area=self.b(M["area"]),
            indoors=self.b(M["indoors"]),
            bright=self.b(M["bright"]),
            dungeon=self.b(M["dungeon"]),
            frame=self.b(M["frame"]),
            link_x=self.w16(M["link_x"]),
            link_y=self.w16(M["link_y"]),
            slip=self.b(M["slip"]),
            linkdo=self.b(M["linkdo"]),
            hearts=self.b(M["hearts"]),
        )  # indoors used by fortress_exit_safe

    def wait_for(self, modules, timeout: float) -> dict:
        end = time.time() + timeout
        while True:
            s = self.state()
            if s["module"] in modules and s["sub"] == 0:
                return s
            if time.time() > end:
                return s
            time.sleep(0.4)


def fmt(s: dict) -> str:
    return (
        f"mod {s['module']:02X}/{s['sub']:02X} room {s['room']:03X} "
        f"dung {s['dungeon']:02X} bright {s['bright']:02X} "
        f"xy=({s['link_x']:04X},{s['link_y']:04X}) slip={s.get('slip', 0):02X} "
        f"do={s.get('linkdo', 0):02X} hearts={s.get('hearts', 0):02X}"
    )


def xy(v: int) -> str:
    return f"{v & 0xFF:02X} {(v >> 8) & 0xFF:02X}"


def room_base(room: int) -> tuple[int, int]:
    return (room & 0x0F) << 9, (room & 0xF0) << 5


def enter_dungeon(c: Client, entrance: int) -> dict:
    c("pause")
    c.poke(
        [
            (M["follower"], 0),
            (M["world"], 0),
            (M["world_flag"], 0),
            (0x7E02B2, 0),
            (0x7E00BC, 0x10),
            (M["entrance"], entrance),
            (M["entrance"] + 1, 0),
            (M["cont"], 1),
            (M["respawn"], 0),
            (M["indoors"], 1),
            (M["sub"], 0),
            (M["subsub"], 0),
            (M["module"], 0x05),
        ]
    )
    c("resume")
    return c.wait_for((0x07,), 12)


def stair_to_room(c: Client, room: int, ox: int = 0x78, oy: int = 0x78) -> dict:
    bx, by = room_base(room)
    c("pause")
    c.poke(
        [
            (M["prev_room"], c.b(M["room"])),
            (M["prev_room"] + 1, c.b(M["room"] + 1)),
            (M["room"], room & 0xFF),
            (M["room"] + 1, room >> 8),
            (M["sub"], 0x0E),
            (M["subsub"], 3),
        ]
    )
    c("resume")
    time.sleep(2.5)
    c("pause")
    bounds = " ".join([xy(by)] * 2 + [xy(by + 0x10)] * 2 + [xy(bx)] * 4)
    c.poke(
        [
            (M["link_x"], xy(bx + ox)),
            (M["link_y"], xy(by + oy)),
            (M["quadrant"], "00 00"),
            (0x7E0600, bounds),
            (0x7E00E0, xy(bx)),
            (0x7E00E2, xy(bx)),
            (0x7E00E6, xy(by)),
            (0x7E00E8, xy(by)),
        ]
    )
    c("resume")
    time.sleep(1.5)
    return c.state()


def hold(c: Client, button: str, frames: int = 40) -> None:
    c("press", button.lower(), "--frames", str(frames))
    time.sleep(frames / 60.0 + 0.3)


def shot(c: Client, path: Path) -> None:
    c("screenshot", "--out", str(path))


def heal(c: Client, hearts: int = 0xA0) -> None:
    """Restore container hearts so damage tiles cannot trip death mid-check."""
    c("pause")
    c.poke([(M["hearts"], hearts), (0x7EF36C, hearts)])  # $7EF36C = max hearts mirror
    c("resume")
    time.sleep(0.2)


def no_boss_warp(room: int) -> bool:
    """Done criterion: 0 warps into Kydreeok boss room $0002."""
    return room != 0x02


def is_pit_transition(s: dict) -> bool:
    """True when WRAM reflects actual pit slip/fall state ($5B >= 2 or $5D == LinkState_Pits)."""
    return s.get("slip", 0) >= 2 or s.get("linkdo", 0) == 0x01


def probe_pit_walk(c: Client, moves: list[tuple[str, int]], settle_s: float = 2.0) -> tuple[bool, dict, str]:
    """Walk Link toward a pit and require real pit entry/damage without warping to $0002."""
    initial = c.state()
    hearts0 = initial["hearts"]
    samples: list[dict] = [initial]

    for direction, frames in moves:
        hold(c, direction, frames)
        samples.append(c.state())

    settle_end = time.time() + settle_s
    while time.time() < settle_end:
        samples.append(c.state())
        time.sleep(0.25)

    # If still mid-fall/submode transition, wait for pit recovery or warp outcome to settle.
    wait_end = time.time() + 4.0
    s = c.state()
    samples.append(s)
    while (s["sub"] != 0 or is_pit_transition(s)) and time.time() < wait_end:
        time.sleep(0.25)
        s = c.state()
        samples.append(s)

    min_hearts = min(sample["hearts"] for sample in samples)
    damaged = s["hearts"] < hearts0 or min_hearts < hearts0
    pit_observed = any(is_pit_transition(sample) for sample in samples)
    rooms_seen = sorted({sample["room"] for sample in samples})
    no_boss_ever = no_boss_warp(s["room"]) and all(no_boss_warp(r) for r in rooms_seen)
    alive = s["module"] != 0x12

    ok = (damaged or pit_observed) and no_boss_ever and alive
    detail = (
        f"{fmt(s)} hearts {hearts0:02X}->{s['hearts']:02X} min={min_hearts:02X} "
        f"pit_observed={pit_observed} damaged={damaged} rooms={[f'0x{r:03X}' for r in rooms_seen]}"
    )
    return ok, s, detail


def exit_overworld(c: Client, room: int) -> dict:
    """Module-$08 underworld exit (suite_runner / dungeon_smoke pattern)."""
    c("pause")
    c.poke(
        [
            (M["room"], room & 0xFF),
            (M["room"] + 1, (room >> 8) & 0xFF),
            (M["cont"], 0),
            (M["respawn"], 0),
            (M["bright"], 0x80),
            (M["hdma"], 0),
            (M["sub"], 0),
            (M["subsub"], 0),
            (M["module"], 0x08),
        ]
    )
    c("resume")
    return c.wait_for((0x09, 0x0B), 12)


def static_rom_checks(rom: Path) -> dict[str, dict]:
    """Byte-level softlock contracts on the candidate ROM."""
    data = rom.read_bytes()

    def pc(addr: int) -> int:
        return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)

    def _static(ok: bool, detail: str) -> dict:
        return {
            "ok": bool(ok),
            "status": "static_ok" if ok else "fail",
            "verification": "static",
            "detail": detail,
        }

    tile_base = pc(0x0E9659)
    checks = {
        "tile_055_pit": _static(
            data[tile_base + 0x55] == 0x20,
            f"UnderworldTileTypes[$055]={data[tile_base + 0x55]:02X} (want $20)",
        ),
        "tile_07C_pit": _static(
            data[tile_base + 0x7C] == 0x20,
            f"UnderworldTileTypes[$07C]={data[tile_base + 0x7C]:02X} (want $20)",
        ),
        "fortress_exit_0b": _static(
            data[0x01637D : 0x01637F] == bytes([0xD4, 0x02]),
            f"PC 0x01637D={data[0x01637D:0x01637F].hex()} (want d402)",
        ),
        "room_0109_not_dark": _static(
            (data[0x1110FE] & 0x01) == 0,
            f"Rm $0109 hdr0={data[0x1110FE]:02X}",
        ),
        "holewarp_af": _static(
            data[0x110C1B] == 0xAF,
            f"Rm $00AF holewarp={data[0x110C1B]:02X}",
        ),
        "holewarp_bf": _static(
            data[0x110CFB] == 0xBF,
            f"Rm $00BF holewarp={data[0x110CFB]:02X}",
        ),
    }
    # RoomsWithPitDamage_Ext at SNES $33:F860 (67 words) — must list AF/BF.
    table_pc = (0x33 & 0x7F) * 0x8000 + (0xF860 & 0x7FFF)
    words = [data[a] | data[a + 1] << 8 for a in range(table_pc, table_pc + 67 * 2, 2)]
    checks["af_in_pit_damage_ext"] = _static(
        0xAF in words,
        f"Oracle_RoomsWithPitDamage_Ext has AF={0xAF in words} (n={len(words)})",
    )
    checks["bf_in_pit_damage_ext"] = _static(
        0xBF in words,
        f"Oracle_RoomsWithPitDamage_Ext has BF={0xBF in words}",
    )
    # P0-1 readiness: custom collision pointer for Rm $0032 (gated base-ROM write).
    cc = data[0x128090 + 0x32 * 3 : 0x128090 + 0x32 * 3 + 3]
    has_cc = cc != b"\x00\x00\x00"
    checks["room_0032_collision_ptr"] = {
        "ok": has_cc,
        "status": "static_ok" if has_cc else "staged_rom_required",
        "verification": "static",
        "staged_rom_required": not has_cc,
        "detail": (
            f"Rm $0032 custom collision ptr={cc.hex()} "
            f"({'present' if has_cc else '000000=staged_rom_required (base-ROM yaze collision apply gated)'})"
        ),
    }
    return checks


def resolve_seed() -> Path:
    if DEFAULT_SEED.exists():
        return DEFAULT_SEED
    if COMMON_SRM.exists():
        return COMMON_SRM
    raise FileNotFoundError(f"No SRAM seed at {DEFAULT_SEED} or {COMMON_SRM}")


def run(rom: Path, out_dir: Path, seed: Path | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    seed = seed or resolve_seed()
    rom_copy = out_dir / "dng01.sfc"
    shutil.copy2(rom, rom_copy)
    home = out_dir / "home"
    (home / "Saves").mkdir(parents=True, exist_ok=True)
    shutil.copy2(seed, home / "Saves" / "dng01.srm")

    result: dict = {
        "rom": str(rom),
        "rom_sha256": hashlib.sha256(rom.read_bytes()).hexdigest(),
        "seed": str(seed),
        "checks": {},
        "gated_checks": [],
        "session_id": None,
        "bookmarks": [],
    }

    def check(
        name: str,
        ok: bool,
        detail: str,
        *,
        verification: str = "runtime",
        status: str | None = None,
        staged_rom_required: bool = False,
    ) -> bool:
        resolved_status = status or (("runtime_ok" if verification == "runtime" else "static_ok") if ok else "fail")
        entry: dict = {
            "ok": bool(ok),
            "status": resolved_status,
            "verification": verification,
            "detail": detail,
        }
        if staged_rom_required:
            entry["staged_rom_required"] = True
        result["checks"][name] = entry
        print(f"  {resolved_status.upper()}: {name} — {detail}", flush=True)
        return ok

    # Static contracts first (lava tiles, fortress exit, holewarp, dark bit, collision ptr)
    for name, info in static_rom_checks(rom).items():
        check(
            f"static_{name}",
            info["ok"],
            info["detail"],
            verification=info["verification"],
            status=info["status"],
            staged_rom_required=bool(info.get("staged_rom_required", False)),
        )

    with NativeSession(OWNER, "dng01-softlock-proof", out_dir / "session", deadline=300) as session:
        result["session_id"] = session.instance
        _pid, socket = session.launch_mesen(rom_copy, home=home)
        c = Client(socket)
        for _ in range(60):
            if socket.exists():
                break
            time.sleep(1)
        time.sleep(2)

        try:
            # 1. Boot
            c("resume")
            for _ in range(50):
                module = c.b(M["module"])
                if module in (0x07, 0x09):
                    break
                c("press", "start", "--frames", "4")
                time.sleep(0.55)
                if module == 0x01:
                    c("press", "a", "--frames", "4")
                    time.sleep(0.55)
            time.sleep(1.5)
            s = c.state()
            check("boot", s["module"] in (0x07, 0x09, 0x0B), fmt(s))

            # 2. D5 entrance $34 (Glacia Estate) then AF/BF pit rooms
            s = enter_dungeon(c, 0x34)
            check("enter_d5", s["module"] == 0x07, fmt(s))
            shot(c, out_dir / "01_d5_enter.png")

            heal(c)
            s = stair_to_room(c, 0xAF)
            check("af_loaded", s["module"] == 0x07 and s["room"] == 0xAF, fmt(s))
            shot(c, out_dir / "02_af_before.png")
            result["bookmarks"].append({"label": "AF pit room", "room": "0xAF", "provenance": "warp"})
            af_moves = [("down", 35), ("right", 25)] * 5
            af_ok, _s, af_detail = probe_pit_walk(c, af_moves)
            check("af_pit_no_holewarp", af_ok, af_detail)
            shot(c, out_dir / "03_af_after.png")

            heal(c)
            s = stair_to_room(c, 0xBF)
            check("bf_loaded", s["module"] == 0x07 and s["room"] == 0xBF, fmt(s))
            shot(c, out_dir / "04_bf_before.png")
            result["bookmarks"].append({"label": "BF pit room", "room": "0xBF", "provenance": "warp"})
            bf_moves = [("down", 35), ("left", 25)] * 5
            bf_ok, _s, bf_detail = probe_pit_walk(c, bf_moves)
            check("bf_pit_no_holewarp", bf_ok, bf_detail)
            shot(c, out_dir / "05_bf_after.png")

            # 3. Potion shop $0109 — must be lit
            heal(c)
            s = stair_to_room(c, 0x109)
            time.sleep(0.8)
            s = c.state()
            check(
                "potion_shop_lit",
                s["room"] == 0x109 and s["bright"] >= 0x0A,
                fmt(s),
            )
            shot(c, out_dir / "06_potion_shop.png")
            result["bookmarks"].append({"label": "Potion shop 0109", "room": "0x109", "provenance": "warp"})

            # 4. Shrine of Power $0073 — load for lava-corner tile coverage.
            #    Note: Fortress $4B Exit $0B is an OW exit-table byte check (static_fortress_exit_0b).
            heal(c)
            # Re-enter D5 first so stair-load stays in module $07 (avoid leftover $10 hang)
            enter_dungeon(c, 0x34)
            s = stair_to_room(c, 0x73, ox=0x78, oy=0x78)
            time.sleep(0.8)
            s = c.state()
            check(
                "shrine_73_loaded",
                s["module"] == 0x07 and s["room"] == 0x73 and no_boss_warp(s["room"]),
                fmt(s),
            )
            shot(c, out_dir / "07_shrine_73.png")
            result["bookmarks"].append({"label": "Shrine room 73", "room": "0x73", "provenance": "warp"})

            # 5. D3 $0032 — enter D3 then stair; motion probe (collision apply may be gated)
            heal(c)
            enter_dungeon(c, 0x2B)  # Kalyxo Castle main
            s = stair_to_room(c, 0x32)
            time.sleep(0.8)
            s = c.state()
            check(
                "d3_32_loaded",
                s["module"] == 0x07 and s["room"] == 0x32 and no_boss_warp(s["room"]),
                fmt(s),
            )
            shot(c, out_dir / "09_d3_32.png")
            result["bookmarks"].append({"label": "D3 room 32", "room": "0x32", "provenance": "warp"})
            moved_any = False
            for ox, oy in ((0x78, 0x78), (0x58, 0x78), (0x98, 0x78), (0x78, 0x58), (0x78, 0x98)):
                bx, by = room_base(0x32)
                c("pause")
                c.poke([(M["link_x"], xy(bx + ox)), (M["link_y"], xy(by + oy))])
                c("resume")
                time.sleep(0.2)
                before = c.state()
                for direction in ("right", "left", "up", "down"):
                    hold(c, direction, 30)
                after = c.state()
                if abs(after["link_x"] - before["link_x"]) + abs(after["link_y"] - before["link_y"]) > 4:
                    moved_any = True
                    break
            has_cc = bool(result["checks"]["static_room_0032_collision_ptr"]["ok"])
            probe_ok = bool(moved_any)
            probe_staged_req = (not probe_ok) and (not has_cc)
            probe_status = "runtime_ok" if probe_ok else ("staged_rom_required" if probe_staged_req else "fail")
            check(
                "d3_32_motion_probe",
                probe_ok,
                f"moved_any={moved_any} {fmt(c.state())}",
                verification="runtime",
                status=probe_status,
                staged_rom_required=probe_staged_req,
            )
            shot(c, out_dir / "10_d3_32_probe.png")

        except Exception as error:  # noqa: BLE001
            check("error", False, f"{type(error).__name__}: {error}")

    result["gated_checks"] = [
        name for name, entry in result["checks"].items() if entry.get("staged_rom_required")
    ]
    required = [c for c in result["checks"].values() if not c.get("staged_rom_required")]
    result["status"] = "PASS" if required and all(c.get("ok") for c in required) else "FAIL"
    (out_dir / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result["status"], flush=True)
    return result


def main() -> int:
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rom", type=Path, required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--seed", type=Path, default=None)
    args = p.parse_args()
    r = run(args.rom.resolve(), args.out_dir.resolve(), args.seed)
    return 0 if r["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
