#!/usr/bin/env python3
"""Sprite & Subtype Registry single-source-of-truth generator.

Reads Sprites/registry.csv and deterministically generates:
  - Sprites/sprite_registry_ids.asm   (base Sprite_* equates + !Sub_* subtype constants)
  - Data/sprite_catalog.json          (machine-readable catalog for Yaze, z3ed, & audits)
  - Docs/Technical/Sprite_Subtype_Catalog.md (human-readable reference catalog)

Also provides a READ-ONLY Yaze label preview/diff helper (--emit-yaze-labels)
that never modifies live .yazeproj/project.yaze files.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any

SPRITE_DEF_RE = re.compile(r"^\s*(Sprite_[A-Za-z0-9_]+)\s*=\s*\$([0-9A-Fa-f]{2})\b\s*(?:;\s*(.*))?$")
LOG_START_RE = re.compile(r"^\s*%log_start\(\"([^\"]+)\"")
LOG_END_RE = re.compile(r"^\s*%log_end\(\"([^\"]+)\"")
INCSRC_RE = re.compile(r"^\s*incsrc\s+\"([^\"]+)\"")
PAREN_LABEL_RE = re.compile(r"^([^(]+?)\s*\(([^)]+)\)$")

BASE_FIELDS = ["name", "id", "paths", "group", "notes", "allow_dupe"]
EXTENDED_FIELDS = [
    "subtype",
    "world_scope",
    "room_scope",
    "display_label",
    "subtype_const",
    "placement_notes",
]
ALL_FIELDS = BASE_FIELDS + EXTENDED_FIELDS
VALID_WORLD_SCOPES = ("Any", "LW", "Eon", "UW", "OW", "SpecialOW")

DEFAULT_ASM = Path("Sprites/all_sprites.asm")
DEFAULT_CSV = Path("Sprites/registry.csv")
DEFAULT_IDS = Path("Sprites/sprite_registry_ids.asm")
DEFAULT_CATALOG = Path("Data/sprite_catalog.json")
DEFAULT_DOC = Path("Docs/Technical/Sprite_Subtype_Catalog.md")


def parse_hex(token: str) -> int | None:
    token = (token or "").strip()
    if not token:
        return None
    if token.startswith("$"):
        token = "0x" + token[1:]
    try:
        return int(token, 0)
    except ValueError:
        return None


def _parse_hex(token: str) -> int | None:
    """Backward-compatible alias."""
    return parse_hex(token)


def parse_subtype(token: str) -> tuple[bool, int | None]:
    """Parse subtype field.

    Returns:
      (True, None) for parameterized wildcard '*'
      (True, 0..255) for concrete hex/int byte
      (False, None) for invalid or empty token
    """
    raw = (token or "").strip()
    if not raw:
        return False, None
    if raw == "*":
        return True, None
    val = parse_hex(raw)
    if val is None or val < 0 or val > 0xFF:
        return False, None
    return True, val


def clean_sprite_name(raw_name: str) -> str:
    """Convert Sprite_KydrogBoss -> Kydrog Boss."""
    stem = raw_name[7:] if raw_name.startswith("Sprite_") else raw_name
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stem)
    spaced = re.sub(r"(?<=[A-Z]{2})(?=[A-Z][a-z])", " ", spaced)
    spaced = spaced.replace("_", " ").replace("NP Cs", "NPCs")
    return re.sub(r"\s+", " ", spaced).strip()


def extract_registry(asm_path: Path) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    current_group: str | None = None
    current_entries: list[dict[str, str]] = []
    current_paths: list[str] = []

    def flush() -> None:
        nonlocal current_entries, current_paths
        if not current_entries:
            current_entries = []
            current_paths = []
            return
        paths = ";".join(current_paths)
        for entry in current_entries:
            entry["paths"] = paths
            entry["group"] = current_group or ""
            entries.append(entry)
        current_entries = []
        current_paths = []

    for line in asm_path.read_text(errors="ignore").splitlines():
        log_start = LOG_START_RE.match(line)
        if log_start:
            flush()
            current_group = log_start.group(1)
            continue

        log_end = LOG_END_RE.match(line)
        if log_end:
            flush()
            current_group = None
            continue

        incsrc = INCSRC_RE.match(line)
        if incsrc:
            current_paths.append(incsrc.group(1))
            continue

        sprite_def = SPRITE_DEF_RE.match(line)
        if sprite_def:
            name = sprite_def.group(1)
            sprite_id = sprite_def.group(2).upper()
            note = (sprite_def.group(3) or "").strip()
            current_entries.append({
                "name": name,
                "id": f"${sprite_id}",
                "paths": "",
                "group": current_group or "",
                "notes": note,
                "allow_dupe": "",
                "subtype": "$00",
                "world_scope": "Any",
                "room_scope": "Any",
                "display_label": clean_sprite_name(name),
                "subtype_const": "",
                "placement_notes": note,
            })

    flush()
    return entries


def write_registry(entries: list[dict[str, str]], csv_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=ALL_FIELDS, lineterminator="\n")
        writer.writeheader()
        for entry in entries:
            writer.writerow({k: entry.get(k, "") for k in ALL_FIELDS})


def load_registry(csv_path: Path) -> list[dict[str, Any]]:
    with csv_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return [dict(row) for row in reader]


def render_ids(registry: list[dict[str, Any]]) -> str:
    """Render Sprites/sprite_registry_ids.asm content deterministically."""
    lines = [
        "; Auto-generated from Sprites/registry.csv",
        "; Do not edit by hand.",
        "",
    ]
    seen_names: dict[str, int] = {}
    subtype_entries: list[tuple[str, int, int, str, str, str]] = []
    seen_sub_consts: dict[str, tuple[int, int]] = {}

    for row in registry:
        name = (row.get("name") or "").strip()
        sprite_id = (row.get("id") or "").strip()
        note = (row.get("notes") or "").strip()
        if not name or not sprite_id:
            continue
        value = parse_hex(sprite_id)
        if value is None:
            raise ValueError(f"Invalid sprite id '{sprite_id}' for {name}")
        if name in seen_names:
            if seen_names[name] != value:
                raise ValueError(
                    f"Sprite name '{name}' has conflicting IDs: "
                    f"${seen_names[name]:02X} vs ${value:02X}"
                )
        else:
            seen_names[name] = value
            line = f"{name} = ${value:02X}"
            if note:
                line += f" ; {note}"
            lines.append(line)

        sub_const = (row.get("subtype_const") or "").strip()
        if sub_const:
            ok, sub_val = parse_subtype(row.get("subtype") or "")
            if not ok or sub_val is None:
                raise ValueError(
                    f"Subtype constant '{sub_const}' on {name} (${value:02X}) "
                    f"requires a concrete hex subtype ($00-$FF)"
                )
            if sub_const in seen_sub_consts:
                prev_id, prev_sub = seen_sub_consts[sub_const]
                if (prev_id, prev_sub) != (value, sub_val):
                    raise ValueError(
                        f"Conflicting subtype constant '{sub_const}': "
                        f"(${prev_id:02X}, sub ${prev_sub:02X}) vs "
                        f"(${value:02X}, sub ${sub_val:02X})"
                    )
            else:
                seen_sub_consts[sub_const] = (value, sub_val)
                label = (row.get("display_label") or clean_sprite_name(name)).strip()
                world = (row.get("world_scope") or "Any").strip() or "Any"
                room = (row.get("room_scope") or "Any").strip() or "Any"
                subtype_entries.append((sub_const, value, sub_val, label, world, room))

    if subtype_entries:
        lines.extend([
            "",
            "; ---------------------------------------------------------",
            "; Named Subtype Constants (SprSubtype, X)",
            "; ---------------------------------------------------------",
            "",
        ])
        for sub_const, spr_id, sub_val, label, world, room in sorted(
            subtype_entries, key=lambda item: (item[1], item[2], item[0])
        ):
            scope = _format_scope_tag(world, room)
            comment = f"${spr_id:02X} {label}"
            if scope:
                comment += f" [{scope}]"
            lines.append(f"{sub_const} = ${sub_val:02X} ; {comment}")

    return "\n".join(lines) + "\n"


def emit_ids(registry: list[dict[str, Any]], out_path: Path) -> None:
    content = render_ids(registry)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")


def _format_scope_tag(world: str, room: str) -> str:
    parts = []
    if world and world != "Any":
        parts.append(world)
    if room and room not in ("Any", "Default"):
        parts.append(room)
    return " / ".join(parts)


def build_yaze_label(variants: list[dict[str, Any]]) -> str:
    """Build a crisp single-line label for Yaze [labels_sprite] / oracle_resource_labels.json."""
    labels: list[str] = []
    for var in variants:
        lbl = (var.get("display_label") or "").strip() or clean_sprite_name(var.get("name", ""))
        if lbl and lbl not in labels:
            labels.append(lbl)
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0]

    # Factor out a common "Prefix (Qualifier)" pattern when all variants share it.
    prefixes: list[str] = []
    qualifiers: list[str] = []
    all_paren = True
    for lbl in labels:
        m = PAREN_LABEL_RE.match(lbl)
        if not m:
            all_paren = False
            break
        prefixes.append(m.group(1).strip())
        qualifiers.append(m.group(2).strip())

    if all_paren and len(set(prefixes)) == 1:
        prefix = prefixes[0]
        if len(qualifiers) <= 4:
            return f"{prefix} ({' / '.join(qualifiers)})"
        return f"{prefix} ({len(qualifiers)} variants: {' / '.join(qualifiers[:3])} / ...)"

    if len(labels) <= 4:
        return " / ".join(labels)
    return f"{' / '.join(labels[:3])} (+{len(labels) - 3} more)"


def _infer_dispatch_axes(variants: list[dict[str, Any]], parameterized: bool) -> list[str]:
    axes: list[str] = []
    subtypes = {v["subtype_hex"] for v in variants}
    worlds = {v["world_scope"] for v in variants if v["world_scope"] != "Any"}
    rooms = {v["room_scope"] for v in variants if v["room_scope"] not in ("Any", "Default")}
    if parameterized:
        axes.append("subtype_parameter")
    elif len(subtypes) > 1:
        axes.append("subtype")
    if len(worlds) > 1 or (len(variants) > 1 and worlds and len({v["world_scope"] for v in variants}) > 1):
        axes.append("world")
    if rooms and len(variants) > 1:
        if any("SprMiscA" in r for r in rooms):
            axes.append("spr_misc_a")
        if any("SprMiscA" not in r for r in rooms):
            axes.append("room_or_area")
    return axes


def build_catalog(registry: list[dict[str, Any]]) -> dict[str, Any]:
    """Build deterministic machine-readable catalog dict from registry rows."""
    grouped: dict[int, list[dict[str, Any]]] = {}
    for row in registry:
        name = (row.get("name") or "").strip()
        raw_id = (row.get("id") or "").strip()
        if not name or not raw_id:
            continue
        sid = parse_hex(raw_id)
        if sid is None:
            raise ValueError(f"Invalid sprite id '{raw_id}' for {name}")
        grouped.setdefault(sid, []).append(row)

    sprites_out: dict[str, Any] = {}
    subtype_constants: dict[str, Any] = {}
    yaze_labels_sprite: dict[str, str] = {}
    oracle_resource_labels_sprite: dict[str, str] = {}
    multi_variant_ids = 0
    parameterized_ids = 0
    total_entries = 0

    for sid in sorted(grouped):
        rows = grouped[sid]
        id_hex = f"${sid:02X}"
        asm_names: list[str] = []
        paths_ordered: list[str] = []
        group_name = ""
        variants: list[dict[str, Any]] = []
        parameterized = False

        for row in rows:
            name = (row.get("name") or "").strip()
            if name and name not in asm_names:
                asm_names.append(name)
            if not group_name:
                group_name = (row.get("group") or "").strip()
            for p in (row.get("paths") or "").split(";"):
                p = p.strip()
                if p and p not in paths_ordered:
                    paths_ordered.append(p)

            sub_raw = (row.get("subtype") or "$00").strip() or "$00"
            ok, sub_val = parse_subtype(sub_raw)
            if not ok:
                raise ValueError(f"Invalid subtype '{sub_raw}' for {name} ({id_hex})")
            if sub_val is None:
                parameterized = True
                sub_hex = "*"
            else:
                sub_hex = f"${sub_val:02X}"

            world = (row.get("world_scope") or "Any").strip() or "Any"
            room = (row.get("room_scope") or "Any").strip() or "Any"
            display_label = (row.get("display_label") or "").strip() or clean_sprite_name(name)
            sub_const = (row.get("subtype_const") or "").strip()
            notes = (row.get("notes") or "").strip()
            placement_notes = (row.get("placement_notes") or "").strip()

            var_entry = {
                "name": name,
                "subtype": sub_val,
                "subtype_hex": sub_hex,
                "world_scope": world,
                "room_scope": room,
                "display_label": display_label,
                "subtype_const": sub_const,
                "notes": notes,
                "placement_notes": placement_notes,
            }
            variants.append(var_entry)
            total_entries += 1

            if sub_const and sub_val is not None:
                if sub_const in subtype_constants:
                    prev = subtype_constants[sub_const]
                    if prev["sprite_id"] != id_hex or prev["value_dec"] != sub_val:
                        raise ValueError(
                            f"Conflicting subtype_const '{sub_const}': "
                            f"{prev['sprite_id']} {prev['value_hex']} vs {id_hex} {sub_hex}"
                        )
                else:
                    subtype_constants[sub_const] = {
                        "value_hex": sub_hex,
                        "value_dec": sub_val,
                        "sprite_id": id_hex,
                        "sprite_id_dec": sid,
                        "sprite_name": name,
                        "display_label": display_label,
                        "world_scope": world,
                        "room_scope": room,
                    }

        # Deterministic variant sort inside each sprite ID:
        # concrete numeric subtype first, then '*', preserving CSV priority order within the same subtype.
        variants.sort(
            key=lambda v: (
                1 if v["subtype"] is None else 0,
                -1 if v["subtype"] is None else v["subtype"],
            )
        )

        yaze_label = build_yaze_label(variants)
        dispatch_axes = _infer_dispatch_axes(variants, parameterized)
        if len(variants) > 1 or parameterized:
            multi_variant_ids += 1
        if parameterized:
            parameterized_ids += 1

        sprites_out[id_hex] = {
            "id_hex": id_hex,
            "id_dec": sid,
            "primary_name": asm_names[0] if asm_names else "",
            "asm_names": asm_names,
            "yaze_label": yaze_label,
            "group": group_name,
            "paths": paths_ordered,
            "parameterized": parameterized,
            "dispatch_axes": dispatch_axes,
            "variants": variants,
        }
        yaze_labels_sprite[str(sid)] = yaze_label
        oracle_resource_labels_sprite[f"0x{sid:02X}"] = yaze_label

    # Sort subtype_constants deterministically by (sprite_id_dec, value_dec, key)
    sorted_sub_consts = dict(
        sorted(
            subtype_constants.items(),
            key=lambda kv: (kv[1]["sprite_id_dec"], kv[1]["value_dec"], kv[0]),
        )
    )

    return {
        "format": "oracle_sprite_catalog_v1",
        "schema_version": 1,
        "generated_from": "Sprites/registry.csv",
        "summary": {
            "base_sprite_ids": len(sprites_out),
            "total_entries": total_entries,
            "multi_variant_ids": multi_variant_ids,
            "parameterized_ids": parameterized_ids,
            "subtype_constants": len(sorted_sub_consts),
        },
        "sprites": sprites_out,
        "subtype_constants": sorted_sub_consts,
        "yaze_labels_sprite": yaze_labels_sprite,
        "oracle_resource_labels_sprite": oracle_resource_labels_sprite,
    }


def render_catalog_json(registry: list[dict[str, Any]]) -> str:
    catalog = build_catalog(registry)
    return json.dumps(catalog, indent=2, ensure_ascii=False) + "\n"


def emit_catalog(registry: list[dict[str, Any]], out_path: Path) -> None:
    content = render_catalog_json(registry)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")


def _md_escape(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def render_doc_markdown(registry: list[dict[str, Any]]) -> str:
    """Render Docs/Technical/Sprite_Subtype_Catalog.md deterministically."""
    catalog = build_catalog(registry)
    s = catalog["summary"]
    sprites = catalog["sprites"]
    sub_consts = catalog["subtype_constants"]

    lines = [
        "# Oracle of Secrets — Custom Sprite & Subtype Catalog",
        "",
        "> **Auto-generated from `Sprites/registry.csv`. Do not edit by hand.**  ",
        "> Regenerate all outputs: `python3 Scripts/Generate/generate_sprite_registry.py --emit-all`  ",
        "> Validate strictly: `python3 Scripts/Validate/validate_sprite_registry.py --strict`",
        "",
        "## Summary",
        "",
        "| Metric | Count |",
        "|---|---:|",
        f"| Tracked Custom / Hooked Sprite IDs | {s['base_sprite_ids']} |",
        f"| Total Tracked Sprite + Subtype / World Entries | {s['total_entries']} |",
        f"| Multi-Variant / Multi-World / Parameterized IDs | {s['multi_variant_ids']} |",
        f"| Parameterized Encounter-Index Sprites (`subtype=*`) | {s['parameterized_ids']} |",
        f"| Named ASM Subtype Constants (`!Sub_*`) | {s['subtype_constants']} |",
        "",
        "## Multi-Variant & Subtype Families (Quick Lookup)",
        "",
        "Every sprite ID with multiple subtypes, Light World / Eon Abyss splits, room overrides, or parameterized subtype indices:",
        "",
        "| ID (Hex / Dec) | Yaze Label | Dispatch Axes | Variants & Subtypes |",
        "|---|---|---|---|",
    ]

    for id_hex, info in sprites.items():
        variants = info["variants"]
        if len(variants) <= 1 and not info["parameterized"]:
            continue
        axes = ", ".join(f"`{a}`" for a in info["dispatch_axes"]) or "—"
        summary_bits: list[str] = []
        for var in variants:
            sub_tok = "`*`" if var["subtype_hex"] == "*" else f"`{var['subtype_hex']}`"
            scope = _format_scope_tag(var["world_scope"], var["room_scope"])
            const_bit = f" (`{var['subtype_const']}`)" if var["subtype_const"] else ""
            scope_bit = f" [{scope}]" if scope else ""
            summary_bits.append(f"{sub_tok} {_md_escape(var['display_label'])}{scope_bit}{const_bit}")
        lines.append(
            f"| `{id_hex}` ({info['id_dec']}) | {_md_escape(info['yaze_label'])} | "
            f"{axes} | {'<br>'.join(summary_bits)} |"
        )

    lines.extend([
        "",
        "## Complete Custom Sprite & Subtype Registry (`$03`–`$F2`)",
        "",
        "| ID | Dec | ASM Symbol | Subtype | Subtype Constant | World | Room / Area Scope | Display Label | Placement & Graphics Notes |",
        "|---|---:|---|---|---|---|---|---|---|",
    ])

    for id_hex, info in sprites.items():
        for var in info["variants"]:
            sub_cell = "`*`" if var["subtype_hex"] == "*" else f"`{var['subtype_hex']}`"
            const_cell = f"`{var['subtype_const']}`" if var["subtype_const"] else "—"
            notes_cell = _md_escape(var["placement_notes"] or var["notes"] or "—")
            lines.append(
                f"| `{id_hex}` | {info['id_dec']} | `{var['name']}` | {sub_cell} | "
                f"{const_cell} | `{var['world_scope']}` | {_md_escape(var['room_scope'])} | "
                f"{_md_escape(var['display_label'])} | {notes_cell} |"
            )

    lines.extend([
        "",
        "## ASM Subtype Constant Index (`!Sub_*`)",
        "",
        "Defined automatically in `Sprites/sprite_registry_ids.asm` (included at the top of `Sprites/all_sprites.asm`).",
        "",
        "| Constant | Value | Sprite ID | Display Label | Scope |",
        "|---|---|---|---|---|",
    ])

    for const_name, meta in sub_consts.items():
        scope = _format_scope_tag(meta["world_scope"], meta["room_scope"]) or "Any"
        lines.append(
            f"| `{const_name}` | `{meta['value_hex']}` | `{meta['sprite_id']}` (`{meta['sprite_name']}`) | "
            f"{_md_escape(meta['display_label'])} | {_md_escape(scope)} |"
        )

    lines.extend([
        "",
        "## Yaze & Tooling Integration",
        "",
        "- **Single Source of Truth:** `Sprites/registry.csv` (12 columns; first 6 columns preserve 100% compatibility with Yaze's `ResourceLabelProvider::ImportOracleSpriteRegistry` and existing test suites).",
        "- **ASM Equates:** `Sprites/sprite_registry_ids.asm` emits base `Sprite_* = $XX` IDs and `!Sub_* = $XX` subtype constants.",
        "- **Machine Catalog:** `Data/sprite_catalog.json` provides structured ID/subtype/world/room metadata plus `yaze_labels_sprite` (decimal keys for `project.yaze` `[labels_sprite]`) and `oracle_resource_labels_sprite` (`0xXX` keys for `Docs/Dev/Planning/oracle_resource_labels.json`).",
        "- **Read-Only Yaze Label Preview / Diff:**",
        "  ```bash",
        "  python3 Scripts/Generate/generate_sprite_registry.py --emit-yaze-labels",
        "  python3 Scripts/Generate/generate_sprite_registry.py --emit-yaze-labels --yaze-project /path/to/Oracle-of-Secrets.yazeproj/project.yaze",
        "  ```",
        "",
    ])

    return "\n".join(lines)


def emit_doc(registry: list[dict[str, Any]], out_path: Path) -> None:
    content = render_doc_markdown(registry)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")


def parse_yaze_project_sprite_labels(project_path: Path) -> dict[int, str]:
    """Read-only parser for [labels_sprite] in a Yaze project.yaze file."""
    labels: dict[int, str] = {}
    in_section = False
    for line in project_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith(";"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            in_section = stripped == "[labels_sprite]"
            continue
        if in_section and "=" in stripped:
            k, v = stripped.split("=", 1)
            k = k.strip()
            v = v.strip()
            try:
                sid = int(k, 0)
            except ValueError:
                continue
            labels[sid] = v
    return labels


def render_yaze_labels(
    registry: list[dict[str, Any]],
    fmt: str = "ini",
    yaze_project: Path | None = None,
) -> str:
    """Produce READ-ONLY Yaze label preview or diff against project.yaze."""
    catalog = build_catalog(registry)
    desired_dec: dict[int, str] = {
        int(k): v for k, v in catalog["yaze_labels_sprite"].items()
    }

    if fmt == "json":
        return json.dumps(
            {"sprite": catalog["oracle_resource_labels_sprite"]},
            indent=2,
            ensure_ascii=False,
        ) + "\n"

    if yaze_project is not None or fmt == "diff":
        if yaze_project is None:
            raise ValueError("--yaze-project is required for diff format")
        if not yaze_project.exists():
            raise FileNotFoundError(f"Yaze project not found: {yaze_project}")
        current = parse_yaze_project_sprite_labels(yaze_project)
        missing = [(sid, desired_dec[sid]) for sid in sorted(desired_dec) if sid not in current]
        changed = [
            (sid, current[sid], desired_dec[sid])
            for sid in sorted(desired_dec)
            if sid in current and current[sid] != desired_dec[sid]
        ]
        unchanged = [
            sid for sid in sorted(desired_dec)
            if sid in current and current[sid] == desired_dec[sid]
        ]
        extra = [(sid, current[sid]) for sid in sorted(current) if sid not in desired_dec]

        lines = [
            "# READ-ONLY PREVIEW — project.yaze was NOT modified",
            f"# Source registry : Sprites/registry.csv ({len(desired_dec)} sprite IDs)",
            f"# Target project  : {yaze_project} ({len(current)} [labels_sprite] entries)",
            f"# Summary         : {len(missing)} missing, {len(changed)} updated, "
            f"{len(unchanged)} unchanged, {len(extra)} extra in project.yaze",
            "",
        ]
        if missing:
            lines.append("## Missing in project.yaze [labels_sprite]")
            for sid, lbl in missing:
                lines.append(f"+ {sid}={lbl}   # ${sid:02X}")
            lines.append("")
        if changed:
            lines.append("## Updated labels (project.yaze -> registry.csv)")
            for sid, old, new in changed:
                lines.append(f"~ {sid}: {old!r} -> {new!r}   # ${sid:02X}")
            lines.append("")
        if extra:
            lines.append("## Extra in project.yaze (not in Sprites/registry.csv — preserved)")
            for sid, old in extra:
                lines.append(f"  {sid}={old}   # ${sid:02X}")
            lines.append("")
        return "\n".join(lines)

    # Default: INI block ready for [labels_sprite]
    lines = [
        "# Auto-generated preview from Sprites/registry.csv (READ-ONLY)",
        "[labels_sprite]",
    ]
    for sid in sorted(desired_dec):
        lines.append(f"{sid}={desired_dec[sid]}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate sprite registry outputs from Sprites/registry.csv")
    parser.add_argument("--extract", action="store_true", help="Extract registry.csv from Sprites/all_sprites.asm")
    parser.add_argument("--emit-ids", action="store_true", help="Emit Sprites/sprite_registry_ids.asm from registry.csv")
    parser.add_argument("--emit-catalog", action="store_true", help="Emit Data/sprite_catalog.json from registry.csv")
    parser.add_argument("--emit-doc", action="store_true", help="Emit Docs/Technical/Sprite_Subtype_Catalog.md from registry.csv")
    parser.add_argument("--emit-all", action="store_true", help="Emit sprite_registry_ids.asm, Data/sprite_catalog.json, and Docs/Technical/Sprite_Subtype_Catalog.md")
    parser.add_argument("--emit-yaze-labels", action="store_true", help="Print READ-ONLY Yaze [labels_sprite] preview or diff (never edits project.yaze)")
    parser.add_argument("--yaze-format", choices=("ini", "json", "diff"), default="ini", help="Output format for --emit-yaze-labels")
    parser.add_argument("--yaze-project", type=Path, default=None, help="Optional READ-ONLY path to project.yaze for label diff preview")
    parser.add_argument("--asm", type=Path, default=DEFAULT_ASM, help="Path to Sprites/all_sprites.asm")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV, help="Path to Sprites/registry.csv")
    parser.add_argument("--out", type=Path, default=DEFAULT_IDS, help="Output ASM path for --emit-ids")
    parser.add_argument("--catalog-out", type=Path, default=DEFAULT_CATALOG, help="Output JSON path for --emit-catalog")
    parser.add_argument("--doc-out", type=Path, default=DEFAULT_DOC, help="Output Markdown path for --emit-doc")
    args = parser.parse_args()

    any_action = (
        args.extract
        or args.emit_ids
        or args.emit_catalog
        or args.emit_doc
        or args.emit_all
        or args.emit_yaze_labels
    )
    if not any_action:
        parser.error("At least one action flag (--extract, --emit-ids, --emit-catalog, --emit-doc, --emit-all, or --emit-yaze-labels) is required.")

    if args.extract:
        entries = extract_registry(args.asm)
        write_registry(entries, args.csv)
        print(f"Wrote {len(entries)} registry entries to {args.csv}")

    if args.emit_ids or args.emit_catalog or args.emit_doc or args.emit_all or args.emit_yaze_labels:
        registry = load_registry(args.csv)

    if args.emit_ids or args.emit_all:
        emit_ids(registry, args.out)
        print(f"Wrote sprite IDs to {args.out}")

    if args.emit_catalog or args.emit_all:
        emit_catalog(registry, args.catalog_out)
        print(f"Wrote sprite catalog to {args.catalog_out}")

    if args.emit_doc or args.emit_all:
        emit_doc(registry, args.doc_out)
        print(f"Wrote sprite subtype docs to {args.doc_out}")

    if args.emit_yaze_labels:
        fmt = "diff" if args.yaze_project is not None and args.yaze_format == "ini" else args.yaze_format
        preview = render_yaze_labels(registry, fmt=fmt, yaze_project=args.yaze_project)
        print(preview, end="")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
