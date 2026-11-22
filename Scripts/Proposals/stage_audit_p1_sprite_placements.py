#!/usr/bin/env python3
"""Staged proposal script for Shard 1 P1-2, P1-3 & P1-9 sprite/spriteset fixes.

NEVER edits the live yaze project ROM, main checkout, worktree, Roms/, or DevBuilds/.
Reads `--rom` strictly read-only, runs in `--dry-run` by default (zero filesystem writes),
and when `--stage-dir` is provided writes only to a copy inside `--stage-dir`.

Proposed fixes (all preimage-guarded & idempotent):
  1. P1-2 Ferryman ($D0) stray spawns & Slot-0 Sheet $BE:
       - Remove stray `0xD0` (`Ferryman`) spawns on `OW $06` (ph1/ph2) and `OW $43` (ph2).
       - Update `sprSet $3C` (PC 0x005C47, OW $30/$31/$38/$39):
           `[56, 57, 62, 63]` (`[$C9,$CA,$D5,$D6]`) -> `[4B, 57, 62, 56]` (`[$BE,$CA,$D5,$C9]`).
       - Populate unused `sprSet $31` (`PC 0x005C1B`) with `[4B, 49, 0C, 44]` (`[$BE,$BC,$7F,$B7]`)
         and assign `OW $99` (`SW_SPR_GFX_PC + $19`, `PC 0x0166FA`) `0x2F -> 0x31`.
       - Populate unused `sprSet $32` (`PC 0x005C1F`) with `[4B, 49, 0C, 11]` (`[$BE,$BC,$7F,$84]`)
         and assign `OOSOW192` `special_sprite_gfx_phase2[$A0..$A1]` `0x04 -> 0x32`.
  2. P1-3 Goron ($F2) Slot-2 Sheet $8B:
       - Update `sprSet $6E` (`UW $00D7` `ss=$2E`, PC 0x005D0F):
           `[2F, 0F, 12, 31]` (`[$A2,$82,$85,$A4]`) -> `[2F, 0F, 18, 31]` (`[$A2,$82,$8B,$A4]`).
       - Populate unused `sprSet $33` (`PC 0x005C23`) with `[3D, 49, 18, 38]` (`[$B0,$BC,$8B,$AB]`),
         assign `OW $36` ph1/ph2 (`PC 0x007AB7`, `0x007AF7`) `0x08 -> 0x33` (leaving `OW $2E` on `0x08`),
         and replace `0x4C` (`Geldman`, Slot 2 `$85`) on `OW $36` ph1/ph2 with `0x71` (`Leever`, Slot 2 `$8B`).
  3. P1-9 OW $5B ph2 duplicate stacked Eon Zoras:
       - Remove the 4 out-of-bounds stacked `0xB8 @(32,32)` records on `OW $5B` ph2,
         preserving `0xB8 @(6,23)` and all other sprites.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets")
LIVE_YAZEPROJ = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")

sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Build"))
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402

SPRITE_BLOCKSET_PC = 0x005B57
OW_SPR_GFX_PC = 0x007A41
SW_SPR_GFX_PC = 0x0166E1
OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)

SPRSET_ZERO = bytes((0x00, 0x00, 0x00, 0x00))

SPRSET_3C_PC = SPRITE_BLOCKSET_PC + 0x3C * 4  # 0x005C47
SPRSET_3C_BEFORE = bytes((0x56, 0x57, 0x62, 0x63))
SPRSET_3C_AFTER = bytes((0x4B, 0x57, 0x62, 0x56))

SPRSET_31_ID = 0x31
SPRSET_31_PC = SPRITE_BLOCKSET_PC + SPRSET_31_ID * 4  # 0x005C1B
SPRSET_31_AFTER = bytes((0x4B, 0x49, 0x0C, 0x44))  # [BE, BC, 7F, B7]

SPRSET_32_ID = 0x32
SPRSET_32_PC = SPRITE_BLOCKSET_PC + SPRSET_32_ID * 4  # 0x005C1F
SPRSET_32_AFTER = bytes((0x4B, 0x49, 0x0C, 0x11))  # [BE, BC, 7F, 84]

SPRSET_33_ID = 0x33
SPRSET_33_PC = SPRITE_BLOCKSET_PC + SPRSET_33_ID * 4  # 0x005C23
SPRSET_33_AFTER = bytes((0x3D, 0x49, 0x18, 0x38))  # [B0, BC, 8B, AB]

SPRSET_6E_PC = SPRITE_BLOCKSET_PC + 0x6E * 4  # 0x005D0F (UW $00D7 ss=$2E)
SPRSET_6E_BEFORE = bytes((0x2F, 0x0F, 0x12, 0x31))  # [A2, 82, 85, A4]
SPRSET_6E_AFTER = bytes((0x2F, 0x0F, 0x18, 0x31))   # [A2, 82, 8B, A4]

OW99_SW_GFX_PC = SW_SPR_GFX_PC + (0x99 - 0x80)  # 0x0166FA
OW36_PH1_GFX_PC = OW_SPR_GFX_PC + 0x40 + 0x36    # 0x007AB7
OW36_PH2_GFX_PC = OW_SPR_GFX_PC + 0x80 + 0x36    # 0x007AF7

DEFAULT_OUTPUT_NAME = "staged_audit_p1_placements.sfc"


def _is_relative_to(path: Path, ancestor: Path) -> bool:
    try:
        path.relative_to(ancestor)
        return True
    except ValueError:
        return False


def validate_safe_write_target(target: Path) -> Path:
    """Refuse writes into protected `.yazeproj`, `Roms/`, `DevBuilds/`, repo, or app roots."""
    resolved = target.expanduser().resolve(strict=False)
    for cand in (target.expanduser(), resolved):
        parts_lower = [p.lower() for p in cand.parts]
        if any(p == ".yazeproj" or p.endswith(".yazeproj") for p in parts_lower):
            raise PermissionError(f"Refusing protected .yazeproj target: {target}")
        if any(p in ("roms", "devbuilds") for p in parts_lower):
            raise PermissionError(f"Refusing protected ROM/DevBuilds target: {target}")

    protected_roots = (
        MAIN_CHECKOUT.resolve(strict=False),
        REPO_ROOT.resolve(strict=False),
        LIVE_YAZEPROJ.resolve(strict=False),
        Path("/Applications").resolve(strict=False),
        (Path.home() / ".yaze").resolve(strict=False),
        (Path.home() / ".local").resolve(strict=False),
    )
    for root in protected_roots:
        if _is_relative_to(resolved, root):
            raise PermissionError(f"Refusing protected path inside {root}: {target}")
    return resolved


def find_z3ed() -> str:
    for cand in (Path.home() / ".local" / "bin" / "z3ed", shutil.which("z3ed")):
        if cand and Path(cand).is_file():
            return str(cand)
    raise RuntimeError("z3ed binary not found")


def _list_ow_sprites_raw(rom: bytes, screen: int, phase: int) -> list[dict[str, Any]]:
    """Read OW sprite records directly from read-only ROM bytes (handles $00-$9F)."""
    ptr = int.from_bytes(rom[OW_SPR_PTRS_EXPANDED[phase] + screen * 2 : OW_SPR_PTRS_EXPANDED[phase] + screen * 2 + 2], "little")
    p = ctp.snes_to_pc(0x090000 | ptr)
    out: list[dict[str, Any]] = []
    idx = 0
    while p + 2 < len(rom) and rom[p] != 0xFF and idx < 64:
        y = rom[p] & 0x3F
        x = rom[p + 1] & 0x3F
        sid = rom[p + 2]
        out.append({"index": idx, "x": x, "y": y, "sid": sid, "pc": p})
        p += 3
        idx += 1
    return out


def _apply_byte_patch(
    buf: bytearray,
    *,
    name: str,
    pc: int,
    before: bytes,
    after: bytes,
    rationale: str,
    apply: bool,
) -> dict[str, Any]:
    cur = bytes(buf[pc : pc + len(after)])
    if cur == after:
        status = "already_applied"
    elif cur == before:
        status = "pending_apply" if not apply else "applied"
        if apply:
            buf[pc : pc + len(after)] = after
    else:
        raise ValueError(
            f"{name}: unexpected bytes {cur.hex()} at PC 0x{pc:06X} "
            f"(expected {before.hex()} or {after.hex()})"
        )
    return {
        "name": name,
        "kind": "bytes",
        "pc_offset": f"0x{pc:06X}",
        "before": cur.hex(),
        "after": after.hex(),
        "status": status,
        "rationale": rationale,
    }


def _plan_sprite_list_ops(rom: bytes) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Compute exact P1-2, P1-3, P1-9 OW sprite remove/replace ops from read-only bytes."""
    ops: list[dict[str, Any]] = []
    summary: list[dict[str, Any]] = []

    # 1. P1-2: Remove stray Ferryman ($D0) on OW $06 ph1/ph2 and OW $43 ph2
    for scr, ph in ((0x06, 1), (0x06, 2), (0x43, 2)):
        sprs = _list_ow_sprites_raw(rom, scr, ph)
        hits = [s for s in sprs if s["sid"] == 0xD0]
        if not hits:
            summary.append({"name": f"rm-d0-ow{scr:02x}-p{ph}", "kind": "sprite_remove", "status": "already_applied", "count": 0})
        else:
            for h in reversed(hits):
                ops.append({"action": "remove", "screen": scr, "phase": ph, "index": h["index"], "sid": 0xD0, "x": h["x"], "y": h["y"]})
            summary.append({
                "name": f"rm-d0-ow{scr:02x}-p{ph}",
                "kind": "sprite_remove",
                "status": "pending_apply",
                "count": len(hits),
                "positions": [(h["x"], h["y"]) for h in hits],
            })

    # 2. P1-3: Replace Geldman ($4C, Slot 2 $85) -> Leever ($71, Slot 2 $8B) on OW $36 ph1/ph2
    for ph in (1, 2):
        sprs = _list_ow_sprites_raw(rom, 0x36, ph)
        geldmans = [s for s in sprs if s["sid"] == 0x4C]
        if not geldmans:
            summary.append({"name": f"ow36-p{ph}-geldman-to-leever", "kind": "sprite_replace", "status": "already_applied", "count": 0})
        else:
            for g in reversed(geldmans):
                ops.append({"action": "replace", "screen": 0x36, "phase": ph, "index": g["index"], "old_sid": 0x4C, "new_sid": 0x71, "x": g["x"], "y": g["y"]})
            summary.append({
                "name": f"ow36-p{ph}-geldman-to-leever",
                "kind": "sprite_replace",
                "status": "pending_apply",
                "count": len(geldmans),
                "positions": [(g["x"], g["y"]) for g in geldmans],
            })

    # 3. P1-9: Deduplicate OW $5B ph2 4x stacked 0xB8 @(32,32) while keeping 0xB8 @(6,23)
    spr5b = _list_ow_sprites_raw(rom, 0x5B, 2)
    stacked = [s for s in spr5b if s["sid"] == 0xB8 and (s["x"], s["y"]) == (32, 32)]
    valid_b8 = [s for s in spr5b if s["sid"] == 0xB8 and (s["x"], s["y"]) == (6, 23)]
    if not valid_b8:
        raise ValueError("OW $5B ph2 missing valid 0xB8 @(6,23) SeaZora")
    if not stacked:
        summary.append({"name": "ow5b-p2-dedup-oob-b8", "kind": "sprite_remove", "status": "already_applied", "count": 0})
    else:
        for st in reversed(stacked):
            ops.append({"action": "remove", "screen": 0x5B, "phase": 2, "index": st["index"], "sid": 0xB8, "x": st["x"], "y": st["y"]})
        summary.append({
            "name": "ow5b-p2-dedup-oob-b8",
            "kind": "sprite_remove",
            "status": "pending_apply",
            "count": len(stacked),
            "positions": [(st["x"], st["y"]) for st in stacked],
        })

    return ops, summary


def _run_z3ed_sprite_ops(rom_path: Path, ops: list[dict[str, Any]]) -> None:
    if not ops:
        return
    z3ed = find_z3ed()
    for op in ops:
        if op["action"] == "remove":
            cmd = [
                z3ed, "overworld-remove-sprite", f"--rom={rom_path}",
                f"--screen=0x{op['screen']:02X}", f"--phase={op['phase']}",
                f"--index={op['index']}", f"--expect-id=0x{op['sid']:02X}",
                "--write", "--format=json",
            ]
        elif op["action"] == "replace":
            cmd = [
                z3ed, "overworld-add-sprite", f"--rom={rom_path}",
                f"--screen=0x{op['screen']:02X}", f"--phase={op['phase']}",
                f"--id=0x{op['new_sid']:02X}", f"--x={op['x']}", f"--y={op['y']}",
                f"--replace-index={op['index']}", "--write", "--format=json",
            ]
        else:
            raise ValueError(f"Unknown sprite op: {op}")
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"z3ed {op} failed (rc={res.returncode}): {res.stdout}\n{res.stderr}")
    for bak in rom_path.parent.glob(f"{rom_path.name}*.bak"):
        bak.unlink(missing_ok=True)


def plan_or_stage(
    rom_path: Path,
    *,
    stage_dir: Path | None = None,
    output_name: str = DEFAULT_OUTPUT_NAME,
    dry_run: bool = False,
) -> dict[str, Any]:
    if stage_dir is not None and not dry_run:
        validate_safe_write_target(stage_dir)
        validate_safe_write_target(stage_dir / output_name)

    raw = rom_path.read_bytes()
    if len(raw) < 0x200000:
        raise ValueError(f"ROM smaller than 2 MiB: 0x{len(raw):X}")
    before_sha = hashlib.sha256(raw).hexdigest()
    buf = bytearray(raw)
    apply_now = stage_dir is not None and not dry_run

    native_dir_meta: tuple[int, int, int, dict[int, tuple[int, int]]] | None = None
    if raw[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + 8] == lnl.MAGIC:
        revision = struct.unpack_from("<H", raw, lnl.DIRECTORY_PC + 8)[0]
        capacity, tail_actor_bank, entries_map = lnl.read_native_directory(
            raw, experimental_page_tile16=True
        )
        native_dir_meta = (revision, capacity, tail_actor_bank, entries_map)

    actions: list[dict[str, Any]] = []
    # Spriteset & OW GFX byte patches (P1-2 & P1-3)
    actions.append(_apply_byte_patch(
        buf, name="p1-2-sprset-3c-docks-ferryman", pc=SPRSET_3C_PC,
        before=SPRSET_3C_BEFORE, after=SPRSET_3C_AFTER,
        rationale="OW $30/$31/$38/$39 sprSet $3C: [$C9,$CA,$D5,$D6] -> [$BE,$CA,$D5,$C9]",
        apply=apply_now,
    ))
    actions.append(_apply_byte_patch(
        buf, name="p1-2-sprset-31-ow99-ferryman", pc=SPRSET_31_PC,
        before=SPRSET_ZERO, after=SPRSET_31_AFTER,
        rationale="Allocate unused sprSet $31 for OW $99: [$BE,$BC,$7F,$B7]",
        apply=apply_now,
    ))
    actions.append(_apply_byte_patch(
        buf, name="p1-2-ow99-sw-sprgfx", pc=OW99_SW_GFX_PC,
        before=bytes([0x2F]), after=bytes([SPRSET_31_ID]),
        rationale="Assign OW $99 SW sprite GFX $2F -> $31 (Slot 0 = $BE)",
        apply=apply_now,
    ))
    actions.append(_apply_byte_patch(
        buf, name="p1-2-sprset-32-owa0-ferryman", pc=SPRSET_32_PC,
        before=SPRSET_ZERO, after=SPRSET_32_AFTER,
        rationale="Allocate unused sprSet $32 for OW $A0 ph2: [$BE,$BC,$7F,$84]",
        apply=apply_now,
    ))

    # OOSOW192 special_sprite_gfx_phase2[$A0..$A1] when native tail descriptor is present
    if raw[0x147000:0x147008] == b"OOSOW192":
        _, native = ctp._native_table_addresses(raw)
        if "special_sprite_gfx_phase2" in native:
            p2_base = native["special_sprite_gfx_phase2"]
            for m in (0xA0, 0xA1):
                actions.append(_apply_byte_patch(
                    buf, name=f"p1-2-ow{m:02x}-ph2-sprgfx", pc=p2_base + m,
                    before=bytes([0x04]), after=bytes([SPRSET_32_ID]),
                    rationale=f"Assign OW ${m:02X} ph2 sprite GFX $04 -> $32 (Slot 0 = $BE)",
                    apply=apply_now,
                ))

    actions.append(_apply_byte_patch(
        buf, name="p1-3-uw00d7-sprset-6e-goron", pc=SPRSET_6E_PC,
        before=SPRSET_6E_BEFORE, after=SPRSET_6E_AFTER,
        rationale="UW $00D7 (ss=$2E -> blockset $6E) Slot 2 $85 -> $8B for Goron ($F2) + Leever ($71)",
        apply=apply_now,
    ))
    actions.append(_apply_byte_patch(
        buf, name="p1-3-sprset-33-ow36-goron", pc=SPRSET_33_PC,
        before=SPRSET_ZERO, after=SPRSET_33_AFTER,
        rationale="Allocate unused sprSet $33 for OW $36 ph1/ph2: [$B0,$BC,$8B,$AB]",
        apply=apply_now,
    ))
    for label, pc in (("ph1", OW36_PH1_GFX_PC), ("ph2", OW36_PH2_GFX_PC)):
        actions.append(_apply_byte_patch(
            buf, name=f"p1-3-ow36-{label}-sprgfx", pc=pc,
            before=bytes([0x08]), after=bytes([SPRSET_33_ID]),
            rationale=f"Assign OW $36 {label} sprite GFX $08 -> $33 (Slot 2 = $8B, keeping OW $2E on $08)",
            apply=apply_now,
        ))

    sprite_ops, sprite_summary = _plan_sprite_list_ops(raw)
    actions.extend(sprite_summary)

    out_path: Path | None = None
    if apply_now:
        assert stage_dir is not None
        safe_dir = validate_safe_write_target(stage_dir)
        out_path = validate_safe_write_target(safe_dir / output_name)
        if out_path == rom_path.resolve(strict=False):
            raise PermissionError(f"Refusing to overwrite input ROM: {out_path}")
        if native_dir_meta is not None:
            revision, capacity, tail_actor_bank, entries_map = native_dir_meta
            dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
            new_dir = lnl._encode_native_directory(
                bytes(buf),
                dir_entries,
                tail_actor_bank=tail_actor_bank,
                capacity=capacity,
                revision=revision,
            )
            buf[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
        safe_dir.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(buf)
        _run_z3ed_sprite_ops(out_path, sprite_ops)
        final_bytes = out_path.read_bytes()
        if native_dir_meta is not None:
            lnl.read_native_directory(final_bytes, experimental_page_tile16=True)
        after_sha = hashlib.sha256(final_bytes).hexdigest()
        mode_label = "stage"
    else:
        after_sha = hashlib.sha256(bytes(buf)).hexdigest()
        mode_label = "dry-run"

    return {
        "mode": mode_label,
        "input_rom": str(rom_path),
        "staged_rom": str(out_path) if out_path is not None else None,
        "input_sha256": before_sha,
        "output_sha256": after_sha,
        "action_count": len(actions),
        "actions": actions,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rom", required=True, type=Path, help="Input ROM (read-only)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Inspect only; zero writes (default)")
    mode.add_argument("--stage-dir", type=Path, default=None, help="Copy --rom into staging dir and patch copy")
    p.add_argument("--output-name", default=DEFAULT_OUTPUT_NAME, help="Output filename inside --stage-dir")
    p.add_argument("--json", action="store_true", help="Print JSON summary")
    return p.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.rom.is_file():
        print(f"error: input ROM not found: {args.rom}", file=sys.stderr)
        return 2
    try:
        res = plan_or_stage(
            args.rom,
            stage_dir=args.stage_dir,
            output_name=args.output_name,
            dry_run=bool(args.dry_run or args.stage_dir is None),
        )
    except PermissionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    except (ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4

    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"[{res['mode']}] {res['input_rom']} sha256={res['input_sha256'][:12]} -> {res['output_sha256'][:12]}")
        for act in res["actions"]:
            print(f"  {act['status']:15s} {act['name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
