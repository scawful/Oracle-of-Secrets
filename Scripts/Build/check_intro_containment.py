#!/usr/bin/env python3
"""Static and ROM BFS audit verifying Part 0 intro Light World containment.

Ensures:
  1. Overworld/special_overworld/edge_guard.asm (.IntroPermissions) strictly locks
     Part 0 intro edge transitions inside ALLOWED_INTRO_MAPS (blocking Loom Beach
     east exits $34->$35 / $3C->$3D -> Goron Mines $36 -> Tail Palace $2F ->
     Deku Maze $2E, plus northern/western/eastern escapes out of Wayward/Docks).
  2. Guarded BFS from Loom Beach ($33) over real ROM Tile16 seam walkability
     cannot reach any map outside ALLOWED_INTRO_MAPS while core story maps stay
     connected.
  3. Kalyxo ferry (Overworld/kalyxo_boat.asm) and Deku Scrub peacetime handlers
     (Sprites/NPCs/deku_scrub.asm) enforce Part 0 / D2 completion gates.
"""
from __future__ import annotations

import argparse
from collections import deque
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
_BUILD_DIR = str(ROOT / "Scripts" / "Build")
if _BUILD_DIR not in sys.path:
    sys.path.insert(0, _BUILD_DIR)

import check_overworld_seams as cos  # noqa: E402

EG_NONE = cos.EG_NONE
EG_R = cos.EG_R
EG_L = cos.EG_L
EG_D = cos.EG_D
EG_U = cos.EG_U
EG_ALL = cos.EG_ALL

DIR_SPECS = (
    ("E", EG_R),
    ("W", EG_L),
    ("S", EG_D),
    ("N", EG_U),
)

ALLOWED_INTRO_MAPS: frozenset[int] = frozenset({
    0x23, 0x24,
    0x2A, 0x2B, 0x2C,
    0x30, 0x31, 0x32, 0x33, 0x34,
    0x3A, 0x3B, 0x3C,
})

REQUIRED_CORE_INTRO_MAPS: frozenset[int] = frozenset({
    0x33, 0x32, 0x2A, 0x2B, 0x23,
})

START_AREA = 0x33

# Map Light World col-7 east seam exits into Special Overworld (check_overworld_seams.py)
CROSS_WORLD_BY_LW: dict[int, int] = dict(cos.CROSS_WORLD_SEAMS)

NON_WALKABLE_CLASSES: frozenset[str] = frozenset({"solid", "deep_water"})


def parse_intro_permissions(root: Path = ROOT) -> tuple[int, ...]:
    """Parse Light World ($00-$3F) Part 0 edge masks from .IntroPermissions."""
    asm_path = root / "Overworld" / "special_overworld" / "edge_guard.asm"
    if not asm_path.is_file():
        raise FileNotFoundError(f"Missing edge guard ASM: {asm_path}")

    symbols = {
        "!EG_NONE": EG_NONE,
        "!EG_R": EG_R,
        "!EG_L": EG_L,
        "!EG_D": EG_D,
        "!EG_U": EG_U,
        "!EG_ALL": EG_ALL,
    }
    in_table = False
    perms: list[int] = []
    for raw in asm_path.read_text(encoding="utf-8", errors="replace").splitlines():
        code = raw.split(";", 1)[0].strip()
        if not code:
            continue
        if code.startswith(".IntroPermissions"):
            in_table = True
            continue
        if not in_table:
            continue
        if code.startswith(".") or code.startswith("}") or code.startswith("print"):
            break
        if code.lower().startswith("db "):
            for tok in code[3:].split(","):
                expr = tok.strip()
                if not expr:
                    continue
                val = 0
                for part in expr.split("|"):
                    part = part.strip()
                    if part in symbols:
                        val |= symbols[part]
                    elif part.startswith("$"):
                        val |= int(part[1:], 16)
                    else:
                        val |= int(part, 0)
                perms.append(val)
    if len(perms) != 64:
        raise ValueError(f"Expected 64 bytes in .IntroPermissions, found {len(perms)}")
    return tuple(perms)


def _neighbor(area: int, direction: str) -> int | None:
    r, c = area >> 3, area & 7
    if direction == "E":
        if c == 7:
            return CROSS_WORLD_BY_LW.get(area)
        return area + 1
    if direction == "W":
        return area - 1 if c > 0 else None
    if direction == "S":
        return area + 8 if r < 7 else None
    if direction == "N":
        return area - 8 if r > 0 else None
    raise ValueError(f"Unknown direction {direction!r}")


def _seam_has_walkable_crossing(ctx: cos.OverworldContext, src: int, dst: int, direction: str) -> bool:
    if dst >= 0x40:
        # Cross-world seam from LW col 7 into SW col 0 uses H border
        ga = ctx.screen_grid(src)
        gb = ctx.screen_grid(dst)
        for i in range(32):
            ca = ctx.tile16_quadrant_classes(src, ga[i][31])
            cb = ctx.tile16_quadrant_classes(dst, gb[i][0])
            if (ca[1] not in NON_WALKABLE_CLASSES and cb[0] not in NON_WALKABLE_CLASSES) or (
                ca[3] not in NON_WALKABLE_CLASSES and cb[2] not in NON_WALKABLE_CLASSES
            ):
                return True
        return False

    if direction == "E":
        map_a, map_b, axis = src, dst, "H"
    elif direction == "W":
        map_a, map_b, axis = dst, src, "H"
    elif direction == "S":
        map_a, map_b, axis = src, dst, "V"
    else:
        map_a, map_b, axis = dst, src, "V"

    ga = ctx.screen_grid(map_a)
    gb = ctx.screen_grid(map_b)
    for i in range(32):
        if axis == "H":
            ca = ctx.tile16_quadrant_classes(map_a, ga[i][31])
            cb = ctx.tile16_quadrant_classes(map_b, gb[i][0])
            pairs = ((ca[1], cb[0]), (ca[3], cb[2]))
        else:
            ca = ctx.tile16_quadrant_classes(map_a, ga[31][i])
            cb = ctx.tile16_quadrant_classes(map_b, gb[0][i])
            pairs = ((ca[2], cb[0]), (ca[3], cb[1]))
        if any(a not in NON_WALKABLE_CLASSES and b not in NON_WALKABLE_CLASSES for a, b in pairs):
            return True
    return False


def verify_asm_gates(root: Path = ROOT) -> list[str]:
    """Static checks for Part 0 intro edge guard, ferry lock, and Deku Scrub gate."""
    errors: list[str] = []

    zs_path = root / "Overworld" / "ZSCustomOverworld.asm"
    zs_txt = zs_path.read_text(encoding="utf-8", errors="replace") if zs_path.is_file() else ""
    if "JSL.l Oracle_LyraEdgeGuard" not in zs_txt:
        errors.append("Overworld/ZSCustomOverworld.asm missing JSL.l Oracle_LyraEdgeGuard hook")

    eg_path = root / "Overworld" / "special_overworld" / "edge_guard.asm"
    eg_txt = eg_path.read_text(encoding="utf-8", errors="replace") if eg_path.is_file() else ""
    for token in (".check_lw_intro", ".IntroPermissions", "!EG_SRAM_GAMESTATE", "!EG_SRAM_STORY2"):
        if token not in eg_txt:
            errors.append(f"Overworld/special_overworld/edge_guard.asm missing {token}")

    boat_path = root / "Overworld" / "kalyxo_boat.asm"
    boat_txt = boat_path.read_text(encoding="utf-8", errors="replace") if boat_path.is_file() else ""
    if "Boat_TravelBlocked:" in boat_txt:
        blocked = boat_txt.split("Boat_TravelBlocked:", 1)[1].split("\n}", 1)[0]
        if "GameState" not in blocked or "StoryProgress2" not in blocked or "!Story2_Part0Storm" not in blocked:
            errors.append("Overworld/kalyxo_boat.asm Boat_TravelBlocked missing Part 0 GameState/StoryProgress2 gate")
    else:
        errors.append("Overworld/kalyxo_boat.asm missing Boat_TravelBlocked")

    deku_path = root / "Sprites" / "NPCs" / "deku_scrub.asm"
    deku_txt = deku_path.read_text(encoding="utf-8", errors="replace") if deku_path.is_file() else ""
    if "Sprite_DekuScrub_Prep:" in deku_txt:
        prep = deku_txt.split("Sprite_DekuScrub_Prep:", 1)[1].split("Sprite_DekuScrub_Main:", 1)[0]
        for token in ("#$2E", "#$2F", "GameState", "!Crystal_D2_TailPalace", "STZ.w SprState, X"):
            if token not in prep:
                errors.append(f"Sprites/NPCs/deku_scrub.asm Sprite_DekuScrub_Prep missing {token}")
    else:
        errors.append("Sprites/NPCs/deku_scrub.asm missing Sprite_DekuScrub_Prep")

    return errors


def validate_intro_permissions_table(perms: tuple[int, ...]) -> list[str]:
    """Validate .IntroPermissions against outer bounds and ALLOWED_INTRO_MAPS."""
    errors: list[str] = []
    if len(perms) != 64:
        return [f"Expected 64 intro permission entries, got {len(perms)}"]

    for m, mask in enumerate(perms):
        if m not in ALLOWED_INTRO_MAPS:
            if mask != EG_NONE:
                errors.append(f"Map 0x{m:02X} is outside ALLOWED_INTRO_MAPS but has mask 0x{mask:02X}")
            continue
        for direction, bit in DIR_SPECS:
            if mask & bit:
                nb = _neighbor(m, direction)
                if nb is None:
                    errors.append(f"Map 0x{m:02X} permits out-of-bounds wrap direction {direction}")
                elif nb not in ALLOWED_INTRO_MAPS:
                    errors.append(
                        f"Map 0x{m:02X} permits direction {direction} into disallowed map 0x{nb:02X}"
                    )
    return errors


def _bfs_maps(
    ctx: cos.OverworldContext,
    *,
    perms: tuple[int, ...] | None,
) -> set[int]:
    visited: set[int] = {START_AREA}
    queue: deque[int] = deque([START_AREA])
    while queue:
        cur = queue.popleft()
        if cur >= 0x40:
            continue
        mask = perms[cur] if perms is not None else EG_ALL
        for direction, bit in DIR_SPECS:
            if not (mask & bit):
                continue
            nb = _neighbor(cur, direction)
            if nb is None or nb in visited:
                continue
            if _seam_has_walkable_crossing(ctx, cur, nb, direction):
                visited.add(nb)
                queue.append(nb)
    return visited


def audit_intro_containment(
    rom: bytes | None = None,
    *,
    root: Path = ROOT,
    intro_perms_override: tuple[int, ...] | None = None,
) -> dict[str, Any]:
    """Run static ASM checks, table bounds checks, and (when ROM provided) terrain BFS."""
    perms = intro_perms_override if intro_perms_override is not None else parse_intro_permissions(root)
    errors = verify_asm_gates(root) + validate_intro_permissions_table(perms)

    report: dict[str, Any] = {
        "root": str(root),
        "allowed_intro_maps": [f"0x{m:02X}" for m in sorted(ALLOWED_INTRO_MAPS)],
        "required_core_maps": [f"0x{m:02X}" for m in sorted(REQUIRED_CORE_INTRO_MAPS)],
        "errors": errors,
        "reachable_unguarded": [],
        "reachable_guarded": [],
        "disallowed_leaks": [],
        "missing_core_maps": [],
    }

    if rom is not None:
        ctx = cos.OverworldContext(rom, root)
        unguarded = _bfs_maps(ctx, perms=None)
        guarded = _bfs_maps(ctx, perms=perms)
        leaks = sorted(m for m in guarded if m not in ALLOWED_INTRO_MAPS)
        missing_core = sorted(m for m in REQUIRED_CORE_INTRO_MAPS if m not in guarded)

        report["reachable_unguarded"] = [f"0x{m:02X}" for m in sorted(unguarded)]
        report["reachable_guarded"] = [f"0x{m:02X}" for m in sorted(guarded)]
        report["blocked_outside_count"] = len(unguarded - guarded)
        report["disallowed_leaks"] = [f"0x{m:02X}" for m in leaks]
        report["missing_core_maps"] = [f"0x{m:02X}" for m in missing_core]

        if leaks:
            errors.append(
                "Part 0 guarded BFS leaked outside ALLOWED_INTRO_MAPS: "
                + ", ".join(f"0x{m:02X}" for m in leaks)
            )
        if missing_core:
            errors.append(
                "Part 0 guarded BFS cannot reach required core maps: "
                + ", ".join(f"0x{m:02X}" for m in missing_core)
            )

    report["status"] = "passed" if not errors else "failed"
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, default=ROOT / "Roms" / "oos168x.sfc")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    rom_bytes = args.rom.read_bytes() if args.rom and args.rom.is_file() else None
    report = audit_intro_containment(rom_bytes, root=args.root.resolve())

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"[*] Part 0 intro containment audit ({report['status']}): "
            f"unguarded={len(report['reachable_unguarded'])} maps -> "
            f"guarded={len(report['reachable_guarded'])} maps"
        )
        if report["errors"]:
            for err in report["errors"]:
                print(f"[FAIL] {err}", file=sys.stderr)
        else:
            print(
                f"[+] Contained to {report['reachable_guarded']}; "
                f"blocked {report.get('blocked_outside_count', 0)} out-of-intro maps."
            )
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
