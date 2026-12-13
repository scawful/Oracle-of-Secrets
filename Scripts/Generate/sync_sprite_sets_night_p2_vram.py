#!/usr/bin/env python3
"""Regenerate Data/overworld/sprite_sets_night_p2_vram.{asm,json} for rev5 .yazeproj/rom + base oos168.sfc."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
import stage_post_b1_night_vram_and_pits as st  # noqa: E402

LIVE_YAZE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
DEFAULT_ROM = ROOT / "Roms/oos168.sfc"
BASE_ROM_CANDIDATES = (
    ROOT / "Roms/oos168.sfc",
    ROOT.parent / "oracle-of-secrets/Roms/oos168.sfc",
    Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
)
OUT_JSON = ROOT / "Data/overworld/sprite_sets_night_p2_vram.json"
OUT_ASM = ROOT / "Data/overworld/sprite_sets_night_p2_vram.asm"
ANCHOR_MAP = 0x1A
BOUND_HEADER = "; Generated for this isolated project build."


def pc_to_snes(pc: int) -> int:
    """Unheadered PC offset -> canonical LoROM SNES address (Asar org space)."""
    if not 0 <= pc < 0x400000:
        raise ValueError(f"PC 0x{pc:X} outside LoROM ROM window")
    snes = ((pc << 1) & 0x7F0000) | (pc & 0x7FFF) | 0x8000
    if st.snes_to_pc(snes) != pc:
        raise ValueError(f"PC 0x{pc:06X} does not round-trip through LoROM")
    return snes


def resolve_base_rom() -> Path | None:
    for cand in BASE_ROM_CANDIDATES:
        if cand.is_file():
            return cand
    return None


def resolve_yaze_rom() -> Path | None:
    return LIVE_YAZE_ROM if LIVE_YAZE_ROM.is_file() else None


def emit_profile(rom: Path, *, profile_name: str | None = None) -> tuple[dict, list[str]]:
    base = bytearray(rom.read_bytes())
    before: dict[int, list[int]] = {}
    for m in st.NIGHT_CONTENTION_MAPS:
        _, list_pc = st._decode_ow_sprite_list_pc(base, m, 2)
        before[m] = [e[3] for e in st._read_ow_sprite_entries(base, list_pc)]
    st.apply_night_vram_fixes(base)
    pal_action = st.apply_map_2f_palette_parity(base)

    anchor_ptr_snes = pc_to_snes(st.OW_SPR_PTRS_EXPANDED[2] + ANCHOR_MAP * 2)
    anchor_ptr16, _ = st._decode_ow_sprite_list_pc(base, ANCHOR_MAP, 2)

    asm_lines: list[str] = []
    if profile_name:
        asm_lines.append(f"  ; Profile: {profile_name} (Map $1A p2 anchor ${anchor_ptr16:04X})")
    maps_meta = []
    base_snap = bytearray(rom.read_bytes())
    for m in st.NIGHT_CONTENTION_MAPS:
        ptr_pc = st.OW_SPR_PTRS_EXPANDED[2] + m * 2
        ptr_table_snes = pc_to_snes(ptr_pc)
        ptr16, list_pc = st._decode_ow_sprite_list_pc(base_snap, m, 2)
        list_snes = pc_to_snes(list_pc)
        patched = st._read_ow_sprite_entries(base, list_pc)
        term_pc = list_pc + len(patched) * 3
        term_snes = pc_to_snes(term_pc)
        maps_meta.append(
            {
                "map_id": f"0x{m:02X}",
                "phase": 2,
                "ptr_snes": f"$09:{ptr16:04X}",
                "list_pc": f"0x{list_pc:06X}",
                "list_snes": f"0x{list_snes:06X}",
                "before_sprite_ids": [f"0x{s:02X}" for s in before[m]],
                "after_sprite_ids": [f"0x{e[3]:02X}" for e in patched],
                "entries": [{"y": y, "x": x, "id": f"0x{sid:02X}"} for _, y, x, sid in patched],
            }
        )
        asm_lines.append(f"  ; Map ${m:02X} p2 ($09:{ptr16:04X} / PC ${list_pc:06X})")
        asm_lines.append(
            f'  assert read2(${ptr_table_snes:06X}) == ${ptr16:04X}, '
            f'"Map ${m:02X} p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"'
        )
        asm_lines.append(
            f'  assert read1(${term_snes:06X}) == $FF, '
            f'"Map ${m:02X} p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"'
        )
        asm_lines.append(f"  org ${list_snes:06X}")
        for _, y, x, sid in patched:
            asm_lines.append(f"    db ${y:02X}, ${x:02X}, ${sid:02X}")
        asm_lines.append("    db $FF")
        asm_lines.append("")

    pal_pc = st.MAP_2F_P0_PAL_PC
    pal_snes = pc_to_snes(pal_pc)
    asm_lines.append(
        f"  ; Map $2F p0 spr_pal parity ($01->$13) @ PC ${pal_pc:06X} / SNES ${pal_snes:06X}"
    )
    asm_lines.append(f"  org ${pal_snes:06X}")
    asm_lines.append(f"    db ${st.MAP_2F_TARGET_PAL:02X}")

    profile_doc = {
        "anchor_ptr_table_snes": f"0x{anchor_ptr_snes:06X}",
        "anchor_ptr16": f"0x{anchor_ptr16:04X}",
        "map_2f_p0_spr_pal": {
            "pc": f"0x{pal_pc:06X}",
            "snes": f"0x{pal_snes:06X}",
            "value": f"0x{st.MAP_2F_TARGET_PAL:02X}",
            "status": pal_action["status"],
        },
        "maps": maps_meta,
    }
    return profile_doc, asm_lines


def format_bound_snapshot(lines: list[str]) -> str:
    return "\n".join([BOUND_HEADER, "pushpc", *lines, "pullpc", ""])


def _validate_bound_profile(rom: Path, manifest: Path) -> tuple[dict, list[str], str]:
    """Decode ROM night p2 lists, verify against manifest rosters and Bank $09 independence."""
    profile, lines = emit_profile(rom)
    known = json.loads(manifest.read_text(encoding="utf-8")).get("profiles", {})

    def roster(p: dict) -> list[tuple[str, list[dict]]]:
        return [(m["map_id"], m["entries"]) for m in p["maps"]]

    matched_name = next(
        (
            name
            for name, p in known.items()
            if roster(profile) == roster(p)
            and all(
                actual["before_sprite_ids"] in (old["before_sprite_ids"], old["after_sprite_ids"])
                for actual, old in zip(profile["maps"], p["maps"])
            )
        ),
        None,
    )
    if matched_name is None:
        raise ValueError("Unrecognized night sprite roster; review its placements before rebuilding")
    # Yaze may share identical lists, including across phases. Every edited
    # night list must be independent of the other Bank 09 sprite readers.
    data = rom.read_bytes()
    touched = {
        int(m["map_id"], 16): range(
            int(m["list_pc"], 16),
            int(m["list_pc"], 16) + 3 * len(m["entries"]) + 1,
        )
        for m in profile["maps"]
    }
    for phase in range(3):
        for area in range(0xA0):
            _, pc = st._decode_ow_sprite_list_pc(data, area, phase)
            stop = pc + len(st._read_ow_sprite_entries(data, pc)) * 3 + 1
            for owner, span in touched.items():
                if (area, phase) != (owner, 2) and pc < span.stop and span.start < stop:
                    raise ValueError(f"Night sprite list ${owner:02X} overlaps ${area:02X} phase {phase}")
    return profile, lines, matched_name


def bind_project_rosters(rom: Path, manifest: Path, output: Path) -> None:
    """Bind the known night rosters to the saved project's current Bank 09 lists."""
    _, lines, _ = _validate_bound_profile(rom, manifest)
    output.write_text(format_bound_snapshot(lines), encoding="utf-8")


def _extract_branch_lines(asm_text: str, anchor_snes: int, anchor_ptr16: int) -> list[str] | None:
    """Extract body lines for a matching if/elseif anchor branch in a multi-profile snapshot."""
    cond = f"READ2(${anchor_snes:06X}) == ${anchor_ptr16:04X}"
    raw_lines = asm_text.splitlines()
    for idx, line in enumerate(raw_lines):
        upper = line.strip().upper()
        if upper in (f"IF {cond}", f"ELSEIF {cond}"):
            body: list[str] = []
            for entry in raw_lines[idx + 1:]:
                low = entry.strip().lower()
                if low.startswith("elseif ") or low in ("else", "endif"):
                    break
                body.append(entry)
            if body and body[0].lstrip().startswith("; Profile:"):
                body = body[1:]
            return body
    return None


def _snapshot_pointer_mismatches(asm_text: str, profile: dict, asm_name: str) -> list[str]:
    expected_by_table: dict[int, list[str]] = {}
    for match in re.finditer(
        r"assert\s+read2\(\$([0-9A-Fa-f]{6})\)\s*==\s*\$([0-9A-Fa-f]{4})",
        asm_text,
    ):
        table_snes = int(match.group(1), 16)
        ptr_hex = f"$09:{int(match.group(2), 16):04X}"
        bucket = expected_by_table.setdefault(table_snes, [])
        if ptr_hex not in bucket:
            bucket.append(ptr_hex)
    mismatches: list[str] = []
    for entry in profile["maps"]:
        map_id = int(entry["map_id"], 16)
        table_snes = pc_to_snes(st.OW_SPR_PTRS_EXPANDED[2] + map_id * 2)
        actual_ptr = entry["ptr_snes"]
        expected_ptrs = expected_by_table.get(table_snes, [])
        if actual_ptr not in expected_ptrs:
            exp_desc = ", ".join(expected_ptrs) if expected_ptrs else "<missing assert>"
            mismatches.append(
                f"  Map ${map_id:02X} p2: ROM has {actual_ptr}, {asm_name} expects {exp_desc}"
            )
    return mismatches


def check_rom_snapshot(rom: Path, manifest: Path, asm_path: Path) -> tuple[bool, str]:
    """Verify the tracked night p2 ASM snapshot matches `rom` without modifying `rom`."""
    if not manifest.is_file():
        return False, f"missing night sprite manifest: {manifest}"
    if not asm_path.is_file():
        return False, f"missing night sprite snapshot: {asm_path}"
    try:
        profile, lines, matched_name = _validate_bound_profile(rom, manifest)
    except (ValueError, KeyError, OSError, json.JSONDecodeError) as exc:
        return False, f"night sprite check failed for {rom}: {exc}"

    asm_text = asm_path.read_text(encoding="utf-8")
    if asm_text == format_bound_snapshot(lines):
        return (
            True,
            f"sprite_sets_night_p2_vram: snapshot matches {rom.name} "
            f"(roster={matched_name}, anchor={profile['anchor_ptr16']})",
        )

    anchor_snes = int(profile["anchor_ptr_table_snes"], 16)
    anchor_ptr16 = int(profile["anchor_ptr16"], 16)
    branch_lines = _extract_branch_lines(asm_text, anchor_snes, anchor_ptr16)
    if branch_lines is not None and branch_lines == lines:
        return (
            True,
            f"sprite_sets_night_p2_vram: branch matches {rom.name} "
            f"(roster={matched_name}, anchor={profile['anchor_ptr16']})",
        )

    mismatches = _snapshot_pointer_mismatches(asm_text, profile, asm_path.name)
    details = (
        "\n".join(mismatches)
        if mismatches
        else f"  {asm_path.name} body does not match expected bound output for {rom.name} (anchor {profile['anchor_ptr16']})"
    )
    msg = (
        f"{asm_path.name} does not match base ROM {rom} "
        f"(anchor {profile['anchor_ptr16']}, matched roster {matched_name}):\n"
        f"{details}\n"
        "This tracked snapshot is bound to a different base ROM's Bank $09 overworld sprite pointers\n"
        "(typically live rev5 .yazeproj/rom vs Roms/oos168.sfc) and would fail Asar asserts.\n"
        "Fix: build the live project via Scripts/Build/dev_project_build.py or package_beta_bps.py\n"
        "(which rebinds the snapshot in an isolated compiler copy). Do not rebind the tracked\n"
        "snapshot in a shared checkout; only inside a disposable copy COPY of the checkout run:\n"
        f"  python3 COPY/Scripts/Generate/sync_sprite_sets_night_p2_vram.py "
        f"--bind-project-rosters {rom} --output COPY/Data/overworld/sprite_sets_night_p2_vram.asm"
    )
    return False, msg


def emit_dual(yaze_rom: Path, base_rom: Path) -> tuple[dict, str]:
    rev5_doc, rev5_lines = emit_profile(yaze_rom, profile_name="yazeproj_rev5")
    base_doc, base_lines = emit_profile(base_rom, profile_name="base_oos168")

    anchor_snes = int(rev5_doc["anchor_ptr_table_snes"], 16)
    rev5_anchor = int(rev5_doc["anchor_ptr16"], 16)
    base_anchor = int(base_doc["anchor_ptr16"], 16)
    if rev5_anchor == base_anchor:
        raise ValueError(
            f"Expected distinct Map $1A p2 anchors for rev5 and base ROMs, both are ${rev5_anchor:04X}"
        )

    asm_lines = [
        "; SPR-07 Night Phase (p2) sprite roster + Map $2F p0 spr_pal parity (P1-2 / P1-3).",
        "; Source: Data/overworld/sprite_sets_night_p2_vram.json (apply via hylian_guard.asm incsrc).",
        "; org addresses are SNES LoROM (Asar), not unheadered PC offsets.",
        "",
        "pushpc",
        f"if read2(${anchor_snes:06X}) == ${rev5_anchor:04X}",
        *rev5_lines,
        f"elseif read2(${anchor_snes:06X}) == ${base_anchor:04X}",
        *base_lines,
        "else",
        '  error "Unknown Map $1A p2 Bank $09 pointer; regenerate sprite_sets_night_p2_vram.asm"',
        "endif",
        "pullpc",
        "",
    ]

    doc = {
        "schema": "oos-sprite-sets-night-p2-vram/v1",
        "rationale": "Night p2 roster edits; clears HylianGuard+Wolfos Slot-1 conflicts on five maps across both rev5 .yazeproj/rom and base oos168.sfc.",
        "castle_quest_maps": [f"0x{m:02X}" for m in st.CASTLE_QUEST_NIGHT_MAPS],
        "coast_night_maps": [f"0x{m:02X}" for m in st.COAST_NIGHT_MAPS],
        "profiles": {
            "yazeproj_rev5": rev5_doc,
            "base_oos168": base_doc,
        },
        "map_2f_p0_spr_pal": rev5_doc["map_2f_p0_spr_pal"],
        "maps": rev5_doc["maps"],
    }
    return doc, "\n".join(asm_lines)


def emit(rom: Path) -> tuple[dict, list[str]]:
    return emit_profile(rom)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=None, help="Repository root containing Data/overworld/sprite_sets_night_p2_vram.{asm,json}")
    ap.add_argument("--manifest", type=Path, default=None, help="Override path to sprite_sets_night_p2_vram.json")
    ap.add_argument("--asm", type=Path, default=None, help="Override path to sprite_sets_night_p2_vram.asm")
    ap.add_argument("--rom", type=Path, default=None, help="Single ROM to verify against sprite_sets_night_p2_vram.asm")
    ap.add_argument("--yaze-rom", type=Path, default=None, help="Rev5 .yazeproj ROM path")
    ap.add_argument("--base-rom", type=Path, default=None, help="Base oos168.sfc path")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--bind-project-rosters", type=Path, metavar="SAVED_ROM",
                    help="Bind this isolated compiler snapshot to a saved project ROM")
    ap.add_argument("--output", type=Path, help="Generated snapshot ASM for --bind-project-rosters")
    args = ap.parse_args()

    manifest_path = (
        args.manifest
        if args.manifest is not None
        else (args.root / "Data/overworld/sprite_sets_night_p2_vram.json" if args.root is not None else OUT_JSON)
    )
    asm_path = (
        args.asm
        if args.asm is not None
        else (args.root / "Data/overworld/sprite_sets_night_p2_vram.asm" if args.root is not None else OUT_ASM)
    )

    if args.bind_project_rosters is not None:
        if args.output is None:
            ap.error("--bind-project-rosters requires --output")
        bind_project_rosters(args.bind_project_rosters, manifest_path, args.output)
        return 0

    if args.rom is not None:
        if not args.rom.is_file():
            print(f"missing ROM: {args.rom}", file=sys.stderr)
            return 2
        if not args.check:
            print("--rom only supports --check (regeneration requires --bind-project-rosters or --yaze-rom + --base-rom)", file=sys.stderr)
            return 2
        ok, msg = check_rom_snapshot(args.rom, manifest_path, asm_path)
        print(msg, file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1

    yaze_rom = args.yaze_rom or resolve_yaze_rom()
    base_rom = args.base_rom or resolve_base_rom()
    if yaze_rom is None or not yaze_rom.is_file():
        print(f"missing rev5 yaze ROM: {args.yaze_rom or LIVE_YAZE_ROM}", file=sys.stderr)
        return 2
    if base_rom is None or not base_rom.is_file():
        print(f"missing base oos168 ROM: {args.base_rom or DEFAULT_ROM}", file=sys.stderr)
        return 2

    doc, asm = emit_dual(yaze_rom, base_rom)
    if args.check:
        if asm_path.read_text(encoding="utf-8") != asm:
            print(f"{asm_path.name} is stale", file=sys.stderr)
            return 1
        if json.loads(manifest_path.read_text(encoding="utf-8")) != doc:
            print(f"{manifest_path.name} is stale", file=sys.stderr)
            return 1
        print("sprite_sets_night_p2_vram: up to date (yazeproj_rev5 + base_oos168)")
        return 0
    manifest_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    asm_path.write_text(asm, encoding="utf-8")
    print(f"wrote {manifest_path.name} + {asm_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
