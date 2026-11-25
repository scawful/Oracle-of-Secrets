#!/usr/bin/env python3
"""Regenerate Data/overworld/sprite_sets_night_p2_vram.asm from the base ROM + stager rules."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
import stage_post_b1_night_vram_and_pits as st  # noqa: E402

DEFAULT_ROM = ROOT / "Roms/oos168.sfc"
OUT_JSON = ROOT / "Data/overworld/sprite_sets_night_p2_vram.json"
OUT_ASM = ROOT / "Data/overworld/sprite_sets_night_p2_vram.asm"


def pc_to_snes(pc: int) -> int:
    """Unheadered PC offset -> canonical LoROM SNES address (Asar org space)."""
    if not 0 <= pc < 0x400000:
        raise ValueError(f"PC 0x{pc:X} outside LoROM ROM window")
    snes = ((pc << 1) & 0x7F0000) | (pc & 0x7FFF) | 0x8000
    if st.snes_to_pc(snes) != pc:
        raise ValueError(f"PC 0x{pc:06X} does not round-trip through LoROM")
    return snes


def emit(rom: Path) -> tuple[dict, str]:
    base = bytearray(rom.read_bytes())
    before: dict[int, list[int]] = {}
    for m in st.NIGHT_CONTENTION_MAPS:
        _, list_pc = st._decode_ow_sprite_list_pc(base, m, 2)
        before[m] = [e[3] for e in st._read_ow_sprite_entries(base, list_pc)]
    st.apply_night_vram_fixes(base)
    pal_action = st.apply_map_2f_palette_parity(base)

    asm_lines = [
        "; SPR-07 Night Phase (p2) sprite roster + Map $2F p0 spr_pal parity (P1-2 / P1-3).",
        "; Source: Data/overworld/sprite_sets_night_p2_vram.json (apply via hylian_guard.asm incsrc).",
        "; org addresses are SNES LoROM (Asar), not unheadered PC offsets.",
        "",
        "pushpc",
    ]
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
        asm_lines.append(f"; Map ${m:02X} p2 ($09:{ptr16:04X} / PC ${list_pc:06X})")
        asm_lines.append(
            f'assert read2(${ptr_table_snes:06X}) == ${ptr16:04X}, '
            f'"Map ${m:02X} p2 Bank $09 pointer drifted; regenerate sprite_sets_night_p2_vram.asm"'
        )
        asm_lines.append(
            f'assert read1(${term_snes:06X}) == $FF, '
            f'"Map ${m:02X} p2 list terminator drifted; regenerate sprite_sets_night_p2_vram.asm"'
        )
        asm_lines.append(f"org ${list_snes:06X}")
        for _, y, x, sid in patched:
            asm_lines.append(f"  db ${y:02X}, ${x:02X}, ${sid:02X}")
        asm_lines.append("  db $FF")
        asm_lines.append("")

    pal_pc = st.MAP_2F_P0_PAL_PC
    pal_snes = pc_to_snes(pal_pc)
    asm_lines.append(
        f"; Map $2F p0 spr_pal parity ($01->$13) @ PC ${pal_pc:06X} / SNES ${pal_snes:06X}"
    )
    asm_lines.append(f"org ${pal_snes:06X}")
    asm_lines.append(f"  db ${st.MAP_2F_TARGET_PAL:02X}")
    asm_lines.append("")
    asm_lines += ["pullpc", ""]

    doc = {
        "schema": "oos-sprite-sets-night-p2-vram/v1",
        "rationale": "Night p2 roster edits; clears HylianGuard+Wolfos Slot-1 conflicts on five maps.",
        "castle_quest_maps": [f"0x{m:02X}" for m in st.CASTLE_QUEST_NIGHT_MAPS],
        "coast_night_maps": [f"0x{m:02X}" for m in st.COAST_NIGHT_MAPS],
        "map_2f_p0_spr_pal": {
            "pc": f"0x{pal_pc:06X}",
            "snes": f"0x{pal_snes:06X}",
            "value": f"0x{st.MAP_2F_TARGET_PAL:02X}",
            "status": pal_action["status"],
        },
        "maps": maps_meta,
    }
    return doc, "\n".join(asm_lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", type=Path, default=DEFAULT_ROM)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if not args.rom.is_file():
        print(f"missing ROM: {args.rom}", file=sys.stderr)
        return 2
    doc, asm = emit(args.rom)
    if args.check:
        if OUT_ASM.read_text(encoding="utf-8") != asm:
            print("sprite_sets_night_p2_vram.asm is stale", file=sys.stderr)
            return 1
        if json.loads(OUT_JSON.read_text(encoding="utf-8")) != doc:
            print("sprite_sets_night_p2_vram.json is stale", file=sys.stderr)
            return 1
        print("sprite_sets_night_p2_vram: up to date")
        return 0
    OUT_JSON.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    OUT_ASM.write_text(asm, encoding="utf-8")
    print(f"wrote {OUT_JSON.name} + {OUT_ASM.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
