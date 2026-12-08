#!/usr/bin/env python3
"""Data-driven Wayward NPC Roster & Trading Table Generator / Validator.

Reads `Data/npcs/npc_roster.json` (`oracle_npc_roster_v1`), validates:
  1. JSON schema & trade-step references.
  2. Consistency with `Data/graphics/yaze_editable_manifest.json` (`active`, PNG, 4BPP).
  3. Slot-1 VRAM multi-pack disjointness across active schedules per (area, hour, cured).
Emits:
  - `Core/Generated/npc_roster_tables.asm` (Bank $6B LUTs + equates; 0 B in Bank $34).
  - Tagged schedule block in `Sprites/NPCs/wayward_villager.asm` (`--emit-schedule`).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
ROSTER_PATH = ROOT / "Data/npcs/npc_roster.json"
MANIFEST_PATH = ROOT / "Data/graphics/yaze_editable_manifest.json"
OUT_ASM_PATH = ROOT / "Core/Generated/npc_roster_tables.asm"
WAYWARD_ASM_PATH = ROOT / "Sprites/NPCs/wayward_villager.asm"

BEGIN_SCHED_MARKER = "; === BEGIN GENERATED WAYWARD SCHEDULE (Data/npcs/npc_roster.json) ==="
END_SCHED_MARKER = "; === END GENERATED WAYWARD SCHEDULE (Data/npcs/npc_roster.json) ==="

WAYWARD_SPRITE_ID = 0x30

VALID_ROLES = frozenset({
    "villager",
    "merchant",
    "quest",
    "trade",
    "ambient",
    "sage",
    "guide",
    "companion",
    "minigame",
    "upgrade",
    "animal",
    "antagonist",
    "object",
})

VALID_STATUSES = frozenset({"shipped", "staged", "paused", "catalog", "planned"})


def parse_hex_or_int(val: Any) -> int:
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("$"):
            return int(s[1:], 16)
        if s.lower().startswith("0x"):
            return int(s[2:], 16)
        return int(s, 10)
    raise ValueError(f"Expected int or hex string, got {val!r}")


def is_wayward_entry(npc: dict[str, Any]) -> bool:
    try:
        return parse_hex_or_int(npc.get("sprite_id", -1)) == WAYWARD_SPRITE_ID
    except Exception:
        return False


def _hours_set(start: int, end: int) -> set[int]:
    if not (0 <= start <= 23 and 0 <= end <= 23):
        raise ValueError(f"Hours must be 0..23, got {start}..{end}")
    if start <= end:
        return set(range(start, end + 1))
    return set(range(start, 24)) | set(range(0, end + 1))


def _cured_states(flags_req: int) -> set[bool]:
    if flags_req == 0x00:
        return {False, True}
    if flags_req & 0x80:
        return {False}
    return {True}


def validate_roster(
    roster: dict[str, Any],
    manifest: dict[str, Any] | None = None,
    *,
    root: Path = ROOT,
) -> list[str]:
    """Validate `npc_roster.json` schema, manifest bindings, and schedule coherence."""
    errors: list[str] = []
    if roster.get("format") != "oracle_npc_roster_v1":
        errors.append(f"Unexpected format: {roster.get('format')!r}")
    if roster.get("schema_version") != 1:
        errors.append(f"Unexpected schema_version: {roster.get('schema_version')!r}")

    trade_steps = roster.get("trade_steps")
    if not isinstance(trade_steps, list) or not trade_steps:
        errors.append("trade_steps must be a non-empty array")
        valid_steps: set[int] = set()
    else:
        valid_steps = set()
        for idx, ts in enumerate(trade_steps):
            if not isinstance(ts, dict):
                errors.append(f"trade_steps[{idx}] must be an object")
                continue
            step = ts.get("step")
            if not isinstance(step, int) or isinstance(step, bool) or not (0 <= step <= 255):
                errors.append(f"trade_steps[{idx}].step invalid: {step!r}")
                continue
            valid_steps.add(step)
            for req_k in ("hex", "key", "const", "label"):
                if not isinstance(ts.get(req_k), str) or not ts[req_k]:
                    errors.append(f"trade_steps[{idx}].{req_k} must be non-empty string")

    manifest_by_id: dict[str, dict[str, Any]] = {}
    if manifest is not None:
        for asset in manifest.get("assets", []):
            if isinstance(asset, dict) and isinstance(asset.get("id"), str):
                manifest_by_id[asset["id"]] = asset

    npcs = roster.get("npcs")
    if not isinstance(npcs, list) or not npcs:
        errors.append("npcs must be a non-empty array")
        return errors

    seen_ids: set[str] = set()
    seen_wayward_subtypes: set[int] = set()
    seen_other_keys: set[tuple[int, int, str, str]] = set()
    # Map (area, hour, cured) -> list of (pack_id, npc_id) for Wayward $30 Slot-1 NMI packs
    occupancy: dict[tuple[int, int, bool], list[tuple[int, str]]] = {}

    req_fields = (
        "npc_id", "label", "sprite_id", "subtype", "subtype_hex", "subtype_const",
        "active", "pack_id", "asset_id", "editable_png", "compiled_4bpp", "bank",
        "donor_source", "size_px", "oam_slots", "npc_role", "trade_step",
        "trade_give_step", "message_ids", "schedule", "notes",
    )

    for idx, npc in enumerate(npcs):
        if not isinstance(npc, dict):
            errors.append(f"npcs[{idx}] must be an object")
            continue
        for k in req_fields:
            if k not in npc:
                errors.append(f"npcs[{idx}] missing field {k!r}")
                break
        else:
            nid = npc["npc_id"]
            if not isinstance(nid, str) or not re.match(r"^[a-z0-9_]+$", nid):
                errors.append(f"Invalid npc_id {nid!r}")
            elif nid in seen_ids:
                errors.append(f"Duplicate npc_id {nid!r}")
            seen_ids.add(nid)

            try:
                sid = parse_hex_or_int(npc["sprite_id"])
                if not (0 <= sid <= 255):
                    raise ValueError(f"out of 0..255 range: {sid}")
            except Exception as exc:
                errors.append(f"{nid}: invalid sprite_id {npc['sprite_id']!r}: {exc}")
                sid = -1

            is_wayward = sid == WAYWARD_SPRITE_ID

            sub = npc["subtype"]
            if not isinstance(sub, int) or isinstance(sub, bool) or not (-1 <= sub <= 255):
                errors.append(f"{nid}: invalid subtype {sub!r}")
            elif sub >= 0:
                if not npc["subtype_hex"] or parse_hex_or_int(npc["subtype_hex"]) != sub:
                    errors.append(f"{nid}: subtype_hex {npc['subtype_hex']!r} != {sub}")
                if is_wayward:
                    if sub in seen_wayward_subtypes:
                        errors.append(f"{nid}: duplicate Wayward subtype {sub}")
                    seen_wayward_subtypes.add(sub)
                    if not npc["subtype_const"]:
                        errors.append(f"{nid}: active/assigned Wayward subtype missing subtype_const")
                elif sid >= 0:
                    w_scope = str(npc.get("world_scope", ""))
                    r_scope = str(npc.get("room_scope", ""))
                    key = (sid, sub, w_scope, r_scope)
                    if key in seen_other_keys:
                        errors.append(
                            f"{nid}: duplicate (sprite_id=${sid:02X}, subtype=${sub:02X}, "
                            f"world_scope={w_scope!r}, room_scope={r_scope!r})"
                        )
                    seen_other_keys.add(key)

            if not isinstance(npc["active"], bool):
                errors.append(f"{nid}: active must be bool")
            if not isinstance(npc["pack_id"], int) or isinstance(npc["pack_id"], bool) or npc["pack_id"] < -1:
                errors.append(f"{nid}: invalid pack_id {npc['pack_id']!r}")
            elif is_wayward and npc["pack_id"] == -1 and npc["active"]:
                errors.append(f"{nid}: unallocated pack_id=-1 cannot be active for Wayward $30")

            role = npc["npc_role"]
            if (
                not isinstance(role, str)
                or role not in VALID_ROLES
                or len(role) > 32
                or any(ch in role for ch in ("\r", "\n", "\x00"))
            ):
                errors.append(f"{nid}: invalid npc_role {role!r}")

            if "status" in npc:
                if npc["status"] not in VALID_STATUSES:
                    errors.append(f"{nid}: invalid status {npc['status']!r}")

            ts = npc["trade_step"]
            if not isinstance(ts, int) or isinstance(ts, bool) or (ts != -1 and ts not in valid_steps):
                errors.append(f"{nid}: invalid trade_step {ts!r}")
            tgs = npc["trade_give_step"]
            if not isinstance(tgs, int) or isinstance(tgs, bool) or (tgs != -1 and tgs not in valid_steps):
                errors.append(f"{nid}: invalid trade_give_step {tgs!r}")
            if role == "trade":
                if ts <= 0 and tgs <= 0:
                    errors.append(f"{nid}: trade NPC requires positive trade_step or trade_give_step")
                if is_wayward and len(npc["message_ids"]) != 4:
                    errors.append(f"{nid}: Wayward trade NPC requires 4 message_ids [pre, offer, thanks, post]")

            mids = npc["message_ids"]
            if not isinstance(mids, list):
                errors.append(f"{nid}: message_ids must be an array")
            else:
                for m_idx, mid_val in enumerate(mids):
                    try:
                        parsed_mid = parse_hex_or_int(mid_val)
                        if not (0 <= parsed_mid <= 0xFFFF):
                            raise ValueError(f"out of 0..65535 range: {parsed_mid}")
                    except Exception as exc:
                        errors.append(f"{nid}.message_ids[{m_idx}] invalid ({mid_val!r}): {exc}")

            size_px = npc["size_px"]
            if not (isinstance(size_px, list) and len(size_px) == 2 and all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in size_px)):
                errors.append(f"{nid}: size_px must be [w, h] positive ints")

            oam = npc["oam_slots"]
            if not isinstance(oam, int) or isinstance(oam, bool) or oam < 0:
                errors.append(f"{nid}: oam_slots must be non-negative int")

            aid = npc["asset_id"]
            if not isinstance(aid, str):
                errors.append(f"{nid}: asset_id must be string")
                aid = ""

            if manifest_by_id and (is_wayward or aid):
                m_entry = manifest_by_id.get(aid)
                if m_entry is None:
                    errors.append(f"{nid}: asset_id {aid!r} missing from yaze_editable_manifest.json")
                else:
                    if (is_wayward or npc["editable_png"]) and m_entry.get("editable_png") != npc["editable_png"]:
                        errors.append(
                            f"{nid}: editable_png {npc['editable_png']!r} != manifest {m_entry.get('editable_png')!r}"
                        )
                    if npc["compiled_4bpp"] and m_entry.get("compiled_4bpp") != npc["compiled_4bpp"]:
                        errors.append(
                            f"{nid}: compiled_4bpp {npc['compiled_4bpp']!r} != manifest {m_entry.get('compiled_4bpp')!r}"
                        )
                    if is_wayward and npc["pack_id"] == -1 and "active" in m_entry:
                        if bool(m_entry["active"]) != bool(npc["active"]):
                            errors.append(
                                f"{nid}: catalog donor active={npc['active']} disagrees with manifest active={m_entry['active']}"
                            )
                    elif aid in ("wayward_mc_cast", "ranch_mc_cast") and not bool(m_entry.get("active", False)):
                        errors.append(f"{nid}: {aid} must be active=true in manifest")

            if is_wayward or npc["editable_png"]:
                png_path = root / npc["editable_png"]
                if not npc["editable_png"] or not png_path.is_file():
                    errors.append(f"{nid}: missing editable_png file {npc['editable_png']!r}")
            if npc["compiled_4bpp"] and not (root / npc["compiled_4bpp"]).is_file():
                errors.append(f"{nid}: missing compiled_4bpp file {npc['compiled_4bpp']!r}")

            sched = npc["schedule"]
            if not isinstance(sched, list):
                errors.append(f"{nid}: schedule must be array")
                continue
            for row_i, row in enumerate(sched):
                try:
                    area = parse_hex_or_int(row["area"])
                    flags_req = parse_hex_or_int(row["flags_req"])
                    sh = int(row["start_hour"])
                    eh = int(row["end_hour"])
                    hrs = _hours_set(sh, eh)
                    cured_opts = _cured_states(flags_req)
                    _ = parse_hex_or_int(row["x"])
                    _ = parse_hex_or_int(row["y"])
                    facing = int(row["facing"])
                    if facing not in (0, 1):
                        raise ValueError(f"facing {facing}")
                except Exception as exc:
                    errors.append(f"{nid}.schedule[{row_i}] invalid: {exc}")
                    continue

                if is_wayward and npc["active"]:
                    row_pack = int(row.get("pack_id", npc["pack_id"]))
                    if row_pack < 0 or sub < 0:
                        errors.append(f"{nid}: active scheduled Wayward NPC requires subtype >= 0 and pack_id >= 0")
                        continue
                    for hr in hrs:
                        for c_state in cured_opts:
                            occupancy.setdefault((area, hr, c_state), []).append((row_pack, nid))

    for (area, hr, c_state), entries in sorted(occupancy.items()):
        packs = {p for p, _ in entries}
        if len(packs) > 1:
            names = ", ".join(f"{n}(p{p})" for p, n in entries)
            errors.append(
                f"Multi-pack Slot-1 conflict on OW ${area:02X} hr={hr:02d} cured={int(c_state)}: {names}"
            )

    return errors


def generate_asm_tables(roster: dict[str, Any]) -> str:
    """Emit `Core/Generated/npc_roster_tables.asm` bytes cleanly (Wayward $30 entries)."""
    assigned = [n for n in roster["npcs"] if is_wayward_entry(n) and int(n["subtype"]) >= 0]
    max_sub = max(int(n["subtype"]) for n in assigned) + 1
    by_sub = {int(n["subtype"]): n for n in assigned}

    pack_lut: list[int] = []
    oam_lut: list[int] = []
    # Solid body half-width beyond the vanilla 16 px barrier box (48 px cart -> 16).
    body_half_lut: list[int] = []
    trade_req_lut: list[int] = []
    trade_give_lut: list[int] = []
    msg_words: list[tuple[int, int, int, int, str]] = []

    for s in range(max_sub):
        n = by_sub.get(s)
        if n is None:
            pack_lut.append(1)
            oam_lut.append(5)
            body_half_lut.append(0)
            trade_req_lut.append(0xFF)
            trade_give_lut.append(0xFF)
            msg_words.append((0x0019, 0x0019, 0x0019, 0x0019, f"unassigned ${s:02X}"))
            continue

        pack_lut.append(int(n["pack_id"]) if int(n["pack_id"]) >= 0 else 1)
        oam_lut.append(int(n["oam_slots"]))
        body_half_lut.append(min(16, max(0, (int(n["size_px"][0]) - 16) // 2)))
        ts = int(n["trade_step"])
        tgs = int(n["trade_give_step"])
        trade_req_lut.append(ts if ts >= 0 else 0xFF)
        trade_give_lut.append(tgs if tgs >= 0 else 0xFF)
        mids = [parse_hex_or_int(m) for m in n["message_ids"]]
        if len(mids) >= 4:
            mw = (mids[0], mids[1], mids[2], mids[3])
        elif len(mids) > 0:
            mw = (mids[0], mids[0], mids[-1], mids[-1])
        else:
            mw = (0x0019, 0x0019, 0x0019, 0x0019)
        msg_words.append((*mw, n["npc_id"]))

    lines: list[str] = [
        "; ==============================================================================",
        "; Core/Generated/npc_roster_tables.asm",
        "; GENERATED FILE — DO NOT EDIT DIRECTLY.",
        "; Source: Data/npcs/npc_roster.json via Scripts/Generate/gen_npc_roster.py",
        "; ==============================================================================",
        "",
        f"WaywardRoster_MaxSubtype = ${max_sub:02X}",
        "WaywardRoster_TradeNone  = $FF",
        "",
        "; Subtype fallback equates for newly added roster actors",
    ]
    for n in assigned:
        const_name = n["subtype_const"].lstrip("!")
        lines.append(f'if not(defined("{const_name}"))')
        lines.append(f'  !{const_name} = ${int(n["subtype"]):02X}')
        lines.append("endif")

    def fmt_bytes(vals: list[int]) -> str:
        return ", ".join(f"${v:02X}" for v in vals)

    lines.extend([
        "",
        "macro WaywardRoster_EmitBank6BTables()",
        "WaywardRoster_PackLut:",
        f"  db {fmt_bytes(pack_lut)}",
        "assert pc()-WaywardRoster_PackLut == WaywardRoster_MaxSubtype",
        "",
        "WaywardRoster_OamCountLut:",
        f"  db {fmt_bytes(oam_lut)}",
        "assert pc()-WaywardRoster_OamCountLut == WaywardRoster_MaxSubtype",
        "",
        "; Solid body half-width beyond the 16 px barrier box: (size_px w - 16) / 2, max 16",
        "WaywardRoster_BodyHalfLut:",
        f"  db {fmt_bytes(body_half_lut)}",
        "assert pc()-WaywardRoster_BodyHalfLut == WaywardRoster_MaxSubtype",
        "",
        "WaywardRoster_TradeReqLut:",
        f"  db {fmt_bytes(trade_req_lut)}",
        "assert pc()-WaywardRoster_TradeReqLut == WaywardRoster_MaxSubtype",
        "",
        "WaywardRoster_TradeGiveLut:",
        f"  db {fmt_bytes(trade_give_lut)}",
        "assert pc()-WaywardRoster_TradeGiveLut == WaywardRoster_MaxSubtype",
        "",
        "; 8-byte stride (4 x 16-bit msg IDs: pre, offer, thanks, post)",
        "WaywardRoster_TradeMsgTable:",
    ])
    for s, (m0, m1, m2, m3, label) in enumerate(msg_words):
        lines.append(f"  dw ${m0:04X}, ${m1:04X}, ${m2:04X}, ${m3:04X} ; ${s:02X} {label}")
    lines.append("assert pc()-WaywardRoster_TradeMsgTable == (WaywardRoster_MaxSubtype*8)")
    lines.append("endmacro")
    lines.append("")
    return "\n".join(lines)


def generate_schedule_block(roster: dict[str, Any]) -> str:
    """Emit deterministic schedule records cleanly preserving test anchors (Wayward $30 entries)."""
    lines: list[str] = [BEGIN_SCHED_MARKER]
    for n in roster["npcs"]:
        if not is_wayward_entry(n):
            continue
        sched = n.get("schedule", [])
        if not sched:
            continue
        active = bool(n["active"])
        const_tok = n["subtype_const"]
        label = n["label"]
        pack_id = n["pack_id"]
        lines.append(f"  ; --- {label} ({n['subtype_hex']}, Pack {pack_id}, active={str(active).lower()}) ---")
        for row in sched:
            area = parse_hex_or_int(row["area"])
            sh = int(row["start_hour"])
            eh = int(row["end_hour"])
            fl = parse_hex_or_int(row["flags_req"])
            fa = int(row["facing"])
            wx = parse_hex_or_int(row["x"])
            wy = parse_hex_or_int(row["y"])
            # Preserve exact column spacing so test_spriteset_slot_ownership matches verbatim!
            prefix = "  " if active else "  ; "
            const_col = f"{const_tok},".ljust(25)
            lines.append(
                f"{prefix}db {const_col} ${area:02X}, {sh:2d}, {eh:2d}, ${fl:02X}, ${fa:02X} : dw ${wx:04X}, ${wy:04X}"
            )
    lines.append(END_SCHED_MARKER)
    return "\n".join(lines)


def _sync_schedule_text(asm_text: str, block: str) -> str:
    if BEGIN_SCHED_MARKER not in asm_text or END_SCHED_MARKER not in asm_text:
        raise RuntimeError(
            f"Missing {BEGIN_SCHED_MARKER!r} / {END_SCHED_MARKER!r} markers in {WAYWARD_ASM_PATH}"
        )
    pattern = re.compile(
        re.escape(BEGIN_SCHED_MARKER) + r".*?" + re.escape(END_SCHED_MARKER),
        re.DOTALL,
    )
    return pattern.sub(lambda _: block, asm_text, count=1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate & generate Data/npcs/npc_roster.json outputs.")
    parser.add_argument("--check", action="store_true", help="Validate JSON, manifest, schedules, and generated files.")
    parser.add_argument("--emit-asm", action="store_true", help="Write Core/Generated/npc_roster_tables.asm.")
    parser.add_argument("--emit-schedule", action="store_true", help="Sync schedule block in wayward_villager.asm.")
    parser.add_argument("--emit-all", action="store_true", help="Write both generated ASM tables and schedule block.")
    args = parser.parse_args(argv)

    roster = json.loads(ROSTER_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    errors = validate_roster(roster, manifest, root=ROOT)
    if errors:
        for err in errors:
            print(f"[error] {err}", file=sys.stderr)
        return 1

    asm_out = generate_asm_tables(roster)
    sched_out = generate_schedule_block(roster)

    if args.check:
        if not OUT_ASM_PATH.is_file() or OUT_ASM_PATH.read_text(encoding="utf-8") != asm_out:
            print(f"[stale] {OUT_ASM_PATH} differs from generated output; run --emit-asm", file=sys.stderr)
            return 1
        wayward_txt = WAYWARD_ASM_PATH.read_text(encoding="utf-8")
        if BEGIN_SCHED_MARKER not in wayward_txt:
            print(f"[stale] Missing schedule markers in {WAYWARD_ASM_PATH}", file=sys.stderr)
            return 1
        expected_wayward = _sync_schedule_text(wayward_txt, sched_out)
        if wayward_txt != expected_wayward:
            print(f"[stale] {WAYWARD_ASM_PATH} schedule block out of sync; run --emit-schedule", file=sys.stderr)
            return 1
        active_cnt = sum(1 for n in roster["npcs"] if n["active"])
        inactive_cnt = sum(1 for n in roster["npcs"] if not n["active"])
        ww_cnt = sum(1 for n in roster["npcs"] if is_wayward_entry(n))
        unique_sids = len({parse_hex_or_int(n["sprite_id"]) for n in roster["npcs"]})
        print(
            f"[ok] npc_roster.json validated ({len(roster['npcs'])} entries across {unique_sids} sprite IDs: "
            f"{active_cnt} active, {inactive_cnt} inactive; {ww_cnt} Wayward $30; 0 multi-pack overlaps)"
        )
        return 0

    do_asm = args.emit_asm or args.emit_all or not (args.emit_schedule or args.check)
    do_sched = args.emit_schedule or args.emit_all
    if do_asm:
        OUT_ASM_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUT_ASM_PATH.write_text(asm_out, encoding="utf-8")
        print(f"[wrote] {OUT_ASM_PATH}")
    if do_sched:
        updated = _sync_schedule_text(WAYWARD_ASM_PATH.read_text(encoding="utf-8"), sched_out)
        WAYWARD_ASM_PATH.write_text(updated, encoding="utf-8")
        print(f"[synced] {WAYWARD_ASM_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
