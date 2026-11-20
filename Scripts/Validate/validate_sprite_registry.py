#!/usr/bin/env python3
"""Validate Sprites/registry.csv and all generated sprite registry outputs.

Checks:
- CSV column structure (no unquoted stray commas or missing columns)
- Valid ASM sprite names and consistent ID mapping per name
- Sprite IDs are valid hex and within bounds ($00-$F2)
- Duplicate IDs require allow_dupe=1
- Strict (id, subtype) collision checks: rejects duplicate (id, subtype) unless
  disambiguated by disjoint world_scope (e.g. LW vs Eon) or non-wildcard room_scope
- Required display_label and valid unique !Sub_* subtype constants
- Source ASM file paths exist when validating inside the repository
- Generated outputs match Sprites/registry.csv with zero drift:
    * Sprites/sprite_registry_ids.asm
    * Data/sprite_catalog.json
    * Docs/Technical/Sprite_Subtype_Catalog.md
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_REGISTRY = Path("Sprites/registry.csv")
DEFAULT_IDS = Path("Sprites/sprite_registry_ids.asm")

ASM_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SUBTYPE_CONST_RE = re.compile(r"^!Sub_[A-Za-z0-9_]+$")

# World scopes that are provably mutually exclusive at runtime.
DISJOINT_WORLD_PAIRS: set[frozenset[str]] = {
    frozenset({"LW", "Eon"}),
    frozenset({"OW", "UW"}),
    frozenset({"SpecialOW", "UW"}),
    frozenset({"SpecialOW", "Eon"}),
}


def _load_generator_module():
    script = Path(__file__).resolve().parents[1] / "Generate" / "generate_sprite_registry.py"
    if not script.exists():
        raise FileNotFoundError(f"{script} not found")
    spec = importlib.util.spec_from_file_location("generate_sprite_registry", script)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load generator module from {script}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _parse_id(value: str) -> int | None:
    token = (value or "").strip()
    if not token:
        return None
    if token.startswith("$"):
        token = "0x" + token[1:]
    try:
        return int(token, 0)
    except ValueError:
        return None


def _truthy(value: str) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "y"}


def _load_registry_with_header(path: Path) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    structure_errors: list[str] = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows: list[dict[str, Any]] = []
        for lineno, row in enumerate(reader, 2):
            if None in row:
                structure_errors.append(
                    f"[error] line {lineno}: unexpected extra CSV column(s) {row[None]!r} "
                    "(check for unquoted commas)"
                )
            if any(v is None for k, v in row.items() if k is not None):
                structure_errors.append(
                    f"[error] line {lineno}: missing CSV column(s) for row {row.get('name', '')!r}"
                )
            rows.append(dict(row))
    return fieldnames, rows, structure_errors


def _worlds_overlap(world_a: str, world_b: str) -> bool:
    if world_a == world_b:
        return True
    if world_a == "Any" or world_b == "Any":
        return True
    if frozenset({world_a, world_b}) in DISJOINT_WORLD_PAIRS:
        return False
    return True


def _scopes_collide(world_a: str, room_a: str, world_b: str, room_b: str) -> str | None:
    """Return a human-readable reason if two (world_scope, room_scope) pairs collide, else None."""
    if world_a == world_b and room_a == room_b:
        return f"duplicate scope ({world_a}, {room_a})"
    # Distinct explicit room/area scopes (neither generic 'Any') cleanly disambiguate.
    if room_a != room_b and room_a != "Any" and room_b != "Any":
        return None
    if not _worlds_overlap(world_a, world_b):
        return None
    return (
        f"overlapping scope ({world_a}, {room_a}) vs ({world_b}, {room_b}); "
        "disambiguate with disjoint world_scope (e.g. LW vs Eon) or distinct non-Any room_scope"
    )


def validate_registry_rows(
    fieldnames: list[str],
    registry: list[dict[str, Any]],
    strict: bool,
    gen: Any,
    repo_root: Path | None = None,
) -> tuple[int, int]:
    errors = 0
    warnings = 0

    has_extended = any(col in fieldnames for col in gen.EXTENDED_FIELDS)
    valid_worlds = set(gen.VALID_WORLD_SCOPES)

    seen_names: dict[str, int] = {}
    ids_to_rows: dict[int, list[tuple[int, dict[str, Any]]]] = {}
    seen_sub_consts: dict[str, tuple[int, int]] = {}
    # Key: (sprite_id, subtype_key) -> list of (lineno, name, world_scope, room_scope)
    id_subtype_scopes: dict[tuple[int, str], list[tuple[int, str, str, str]]] = {}
    # Key: sprite_id -> list of (lineno, name, subtype_key, world_scope, room_scope)
    id_all_entries: dict[int, list[tuple[int, str, str, str, str]]] = {}

    for idx, row in enumerate(registry, 2):
        name = (row.get("name") or "").strip()
        value = (row.get("id") or "").strip()
        if not name:
            if strict:
                errors += 1
                print(f"[error] line {idx}: missing sprite name")
            else:
                warnings += 1
                print(f"[warn] line {idx}: missing sprite name")
            continue
        if not ASM_IDENT_RE.match(name):
            errors += 1
            print(f"[error] line {idx}: invalid ASM sprite name '{name}'")

        sprite_id = _parse_id(value)
        if sprite_id is None:
            errors += 1
            print(f"[error] line {idx} ({name}): invalid id '{value}'")
            continue
        if sprite_id < 0 or sprite_id > 0xF2:
            errors += 1
            print(f"[error] line {idx} ({name}): id ${sprite_id:02X} out of range ($00-$F2)")
        if name in seen_names and seen_names[name] != sprite_id:
            errors += 1
            print(
                f"[error] line {idx} ({name}): conflicting ids "
                f"${seen_names[name]:02X} vs ${sprite_id:02X}"
            )
        seen_names[name] = sprite_id
        ids_to_rows.setdefault(sprite_id, []).append((idx, row))

        if repo_root is not None:
            for rel_path in (row.get("paths") or "").split(";"):
                rel_path = rel_path.strip()
                if rel_path and not (repo_root / rel_path).exists():
                    errors += 1
                    print(f"[error] line {idx} ({name}): source path not found '{rel_path}'")

        if has_extended or strict:
            sub_raw = (row.get("subtype") or "").strip()
            ok_sub, sub_val = gen.parse_subtype(sub_raw)
            if not ok_sub:
                errors += 1
                print(
                    f"[error] line {idx} ({name} ${sprite_id:02X}): "
                    f"invalid subtype '{sub_raw}' (expected $00-$FF or '*')"
                )
                sub_key = f"INVALID:{sub_raw}"
            else:
                sub_key = "*" if sub_val is None else f"${sub_val:02X}"

            world = (row.get("world_scope") or "").strip()
            if not world:
                errors += 1
                print(f"[error] line {idx} ({name} ${sprite_id:02X}): missing world_scope")
                world = "Any"
            elif world not in valid_worlds:
                errors += 1
                print(
                    f"[error] line {idx} ({name} ${sprite_id:02X}): "
                    f"invalid world_scope '{world}' (expected one of {', '.join(gen.VALID_WORLD_SCOPES)})"
                )

            room = (row.get("room_scope") or "").strip()
            if not room:
                if strict:
                    errors += 1
                    print(f"[error] line {idx} ({name} ${sprite_id:02X}): missing room_scope (use 'Any' or 'Default')")
                room = "Any"

            display_label = (row.get("display_label") or "").strip()
            if not display_label:
                errors += 1
                print(f"[error] line {idx} ({name} ${sprite_id:02X}): missing display_label")

            sub_const = (row.get("subtype_const") or "").strip()
            if sub_const:
                if not SUBTYPE_CONST_RE.match(sub_const):
                    errors += 1
                    print(
                        f"[error] line {idx} ({name} ${sprite_id:02X}): "
                        f"invalid subtype_const '{sub_const}' (expected !Sub_<Name>)"
                    )
                elif ok_sub and sub_val is None:
                    errors += 1
                    print(
                        f"[error] line {idx} ({name} ${sprite_id:02X}): "
                        f"parameterized subtype '*' cannot define subtype_const '{sub_const}'"
                    )
                elif ok_sub and sub_val is not None:
                    if sub_const in seen_sub_consts:
                        prev_id, prev_sub = seen_sub_consts[sub_const]
                        if (prev_id, prev_sub) != (sprite_id, sub_val):
                            errors += 1
                            print(
                                f"[error] line {idx} ({name}): subtype_const '{sub_const}' "
                                f"conflicts with (${prev_id:02X}, sub ${prev_sub:02X}) vs "
                                f"(${sprite_id:02X}, sub ${sub_val:02X})"
                            )
                    else:
                        seen_sub_consts[sub_const] = (sprite_id, sub_val)
            elif strict and ok_sub and sub_val is not None and sub_val != 0:
                errors += 1
                print(
                    f"[error] line {idx} ({name} ${sprite_id:02X} sub {sub_key}): "
                    "non-zero subtype requires a named subtype_const (!Sub_*)"
                )

            if ok_sub:
                id_subtype_scopes.setdefault((sprite_id, sub_key), []).append(
                    (idx, name, world, room)
                )
                id_all_entries.setdefault(sprite_id, []).append(
                    (idx, name, sub_key, world, room)
                )

    # Legacy allow_dupe check on duplicate base sprite IDs
    for sprite_id, row_pairs in sorted(ids_to_rows.items()):
        if len(row_pairs) <= 1:
            continue
        allowed = all(_truthy(row.get("allow_dupe", "")) for _, row in row_pairs)
        if allowed:
            continue
        names = ", ".join(row.get("name", "") for _, row in row_pairs)
        msg = f"[warn] duplicate id ${sprite_id:02X}: {names}"
        if strict:
            errors += 1
            print(msg.replace("[warn]", "[error]"))
        else:
            warnings += 1
            print(msg)

    # Strict (id, subtype) collision check
    if has_extended or strict:
        for (sprite_id, sub_key), entries in sorted(id_subtype_scopes.items()):
            if len(entries) <= 1:
                continue
            for i in range(len(entries)):
                l1, n1, w1, r1 = entries[i]
                for j in range(i + 1, len(entries)):
                    l2, n2, w2, r2 = entries[j]
                    reason = _scopes_collide(w1, r1, w2, r2)
                    if reason is not None:
                        errors += 1
                        print(
                            f"[error] duplicate (id=${sprite_id:02X}, subtype={sub_key}) "
                            f"between line {l1} ({n1}) and line {l2} ({n2}): {reason}"
                        )

        # Reject mixing parameterized '*' with concrete subtypes in overlapping scopes
        for sprite_id, entries in sorted(id_all_entries.items()):
            wild = [e for e in entries if e[2] == "*"]
            concrete = [e for e in entries if e[2] != "*"]
            if not wild or not concrete:
                continue
            for l1, n1, _, w1, r1 in wild:
                for l2, n2, s2, w2, r2 in concrete:
                    reason = _scopes_collide(w1, r1, w2, r2)
                    if reason is not None:
                        errors += 1
                        print(
                            f"[error] sprite ${sprite_id:02X} mixes wildcard subtype '*' "
                            f"(line {l1} {n1}) with concrete subtype {s2} (line {l2} {n2}): {reason}"
                        )

    if warnings and not strict:
        print(f"[warn] {warnings} warning(s) in sprite registry")
    return errors, warnings


def _check_generated_text(label: str, expected: str, target: Path, hint: str) -> bool:
    existing = target.read_text(encoding="utf-8") if target.exists() else ""
    if expected != existing:
        print(f"[error] {label} ({target}) is out of date ({hint})")
        return False
    return True


def _infer_repo_root(registry_csv: Path) -> Path | None:
    resolved = registry_csv.resolve()
    if resolved.name == "registry.csv" and resolved.parent.name == "Sprites":
        candidate = resolved.parents[1]
        if (candidate / "Sprites").is_dir():
            return candidate
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate sprite registry and generated outputs")
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY, help="Path to registry.csv")
    parser.add_argument("--ids", type=Path, default=DEFAULT_IDS, help="Path to sprite_registry_ids.asm")
    parser.add_argument("--catalog", type=Path, default=None, help="Path to Data/sprite_catalog.json")
    parser.add_argument("--doc", type=Path, default=None, help="Path to Docs/Technical/Sprite_Subtype_Catalog.md")
    parser.add_argument("--strict", action="store_true", help="Strict validation of IDs, subtypes, scopes, labels, and constants")
    parser.add_argument("--check", action="store_true", help="Alias for --strict with full drift checks against all generated outputs")
    parser.add_argument("--check-paths", action="store_true", help="Verify all ASM paths in registry.csv exist on disk")
    parser.add_argument("--no-ids", action="store_true", help="Skip sprite_registry_ids.asm drift check")
    parser.add_argument("--no-catalog", action="store_true", help="Skip Data/sprite_catalog.json drift check")
    parser.add_argument("--no-doc", action="store_true", help="Skip Docs/Technical/Sprite_Subtype_Catalog.md drift check")
    parser.add_argument("--emit-yaze-labels", action="store_true", help="Print READ-ONLY Yaze [labels_sprite] preview or diff after validation")
    parser.add_argument("--yaze-project", type=Path, default=None, help="Optional READ-ONLY path to project.yaze for label diff preview")
    args = parser.parse_args(argv)

    strict = args.strict or args.check

    if not args.registry.exists():
        print(f"[error] registry not found: {args.registry}")
        return 1

    try:
        gen = _load_generator_module()
    except Exception as exc:
        print(f"[error] {exc}")
        return 1

    fieldnames, registry, structure_errors = _load_registry_with_header(args.registry)
    errors = len(structure_errors)
    for err in structure_errors:
        print(err)

    repo_root = _infer_repo_root(args.registry)
    path_root = repo_root if (args.check_paths or repo_root is not None) else None
    if args.check_paths and path_root is None:
        path_root = Path.cwd()

    val_errors, _ = validate_registry_rows(fieldnames, registry, strict, gen, repo_root=path_root)
    errors += val_errors

    if errors == 0:
        if not args.no_ids:
            try:
                expected_ids = gen.render_ids(registry)
            except ValueError as exc:
                print(f"[error] {exc}")
                errors += 1
            else:
                if not _check_generated_text(
                    "Sprites/sprite_registry_ids.asm",
                    expected_ids,
                    args.ids,
                    "re-run: python3 Scripts/Generate/generate_sprite_registry.py --emit-all",
                ):
                    errors += 1

        catalog_path = args.catalog
        if catalog_path is None and not args.no_catalog:
            if repo_root is not None:
                catalog_path = repo_root / "Data" / "sprite_catalog.json"
            elif args.check:
                catalog_path = gen.DEFAULT_CATALOG
        if catalog_path is not None and not args.no_catalog:
            try:
                expected_cat = gen.render_catalog_json(registry)
            except ValueError as exc:
                print(f"[error] {exc}")
                errors += 1
            else:
                if not _check_generated_text(
                    "Data/sprite_catalog.json",
                    expected_cat,
                    catalog_path,
                    "re-run: python3 Scripts/Generate/generate_sprite_registry.py --emit-all",
                ):
                    errors += 1

        doc_path = args.doc
        if doc_path is None and not args.no_doc:
            if repo_root is not None:
                doc_path = repo_root / "Docs" / "Technical" / "Sprite_Subtype_Catalog.md"
            elif args.check:
                doc_path = gen.DEFAULT_DOC
        if doc_path is not None and not args.no_doc:
            try:
                expected_doc = gen.render_doc_markdown(registry)
            except ValueError as exc:
                print(f"[error] {exc}")
                errors += 1
            else:
                if not _check_generated_text(
                    "Docs/Technical/Sprite_Subtype_Catalog.md",
                    expected_doc,
                    doc_path,
                    "re-run: python3 Scripts/Generate/generate_sprite_registry.py --emit-all",
                ):
                    errors += 1

    if errors:
        print(f"[error] {errors} error(s) in sprite registry")
        return 1

    print("sprite registry OK")

    if args.emit_yaze_labels:
        fmt = "diff" if args.yaze_project is not None else "ini"
        print(gen.render_yaze_labels(registry, fmt=fmt, yaze_project=args.yaze_project), end="")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
