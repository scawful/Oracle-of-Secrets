#!/usr/bin/env python3
"""Canonical Oracle of Secrets room/map/region name resolver and terminology linter."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

# Built-in canonical terminology lint rules paired with dynamic glossary/registry rules
STATIC_LINT_RULES: list[dict[str, Any]] = [
    {
        "id": "DEPRECATED_GARO_DESERT",
        "pattern": re.compile(r"\bGaro\s+Desert\b", re.IGNORECASE),
        "severity": "warning",
        "message": "Deprecated area name 'Garo Desert'; canonical overworld name on 0x36/0x37/0x3E/0x3F is 'Red Rock Desert'.",
        "replacement": "Red Rock Desert",
    },
    {
        "id": "AMBIGUOUS_D6_VS_ROOM_D6",
        "pattern": re.compile(r"(?<![A-Za-z0-9_])(?:D6|\$D6|0xD6)(?![A-Za-z0-9_])"),
        "severity": "warning",
        "message": (
            "Ambiguous token 'D6' / '$D6' / '0xD6': clarify whether referring to dungeon 'D6_goron_mines' (OW 0x36, room 0x98) "
            "or dungeon room '0xD6' (D7_dragon_ship entrance)."
        ),
    },
    {
        "id": "MISNUMBERED_GLACIA_D6",
        "pattern": re.compile(r"\bD6[-_ ]+Glacia(?:[-_ ]+Estate)?\b", re.IGNORECASE),
        "severity": "warning",
        "message": "Canonical repo ID for Glacia Estate is 'D5_glacia_estate' (OW 0x06, room 0xDB), not D6.",
        "replacement": "D5_glacia_estate",
    },
    {
        "id": "AMBIGUOUS_DRAGON_SHIP",
        "pattern": re.compile(r"\bDragon\s+Ship\b", re.IGNORECASE),
        "severity": "info",
        "message": (
            "Context check for 'Dragon Ship': distinguish dungeon 'D7_dragon_ship' (entrance room 0xD6) "
            "from overworld areas 0x38/0x39 ('Dragon Ship')."
        ),
    },
]

_ASM_STRING_RE = re.compile(r'^\s*(?:db|dw)\s+"([^"]+)"')
_HEX_RE = re.compile(r"^(?:0x|\$)?([0-9A-Fa-f]+)$")


def parse_id(raw: str | int) -> int:
    if isinstance(raw, int):
        return raw
    s = raw.strip()
    if s.lower().startswith("0x"):
        return int(s, 16)
    if s.startswith("$"):
        return int(s[1:], 16)
    if re.fullmatch(r"[0-9A-Fa-f]+", s) and any(c in "abcdefABCDEF" for c in s):
        return int(s, 16)
    return int(s, 10)


def _parse_asm_name_tables(asm_paths: list[Path]) -> dict[str, list[str]]:
    tables: dict[str, list[str]] = {}
    current_label: str | None = None
    for p in asm_paths:
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            code = line.split(";", 1)[0].strip()
            if not code:
                continue
            m_lbl = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:?$", code)
            if m_lbl and not code.lower().startswith(("db ", "dw ", "dl ", "org ", "assert ")):
                current_label = m_lbl.group(1)
                tables.setdefault(current_label, [])
                continue
            if current_label:
                if code.lower().startswith("macro "):
                    current_label = None
                    continue
                m_str = re.search(r'"([^"]+)"', code)
                if m_str:
                    val = m_str.group(1).rstrip("_").replace("_", " ").strip()
                    tables[current_label].append(val)
    return tables


def _parse_glossary_deprecated_terms(glossary_path: Path) -> list[dict[str, str]]:
    if not glossary_path.is_file():
        return []
    entries: list[dict[str, str]] = []
    for line in glossary_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "`" in line and ("avoid" in line.lower() or "deprecated" in line.lower() or "legacy" in line.lower()):
            entries.append({"line": line.strip()})
    return entries


class NameRegistry:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.loc_reg = json.loads((self.root / "Data/location_registry.json").read_text(encoding="utf-8"))
        self.dungeon_meta = json.loads((self.root / "Data/dungeon_metadata.json").read_text(encoding="utf-8"))

        asm_sources = [
            self.root / "Menu/menu_map_names.asm",
            self.root / "Data/Generated/dungeon_location_names.asm",
            self.root / "Data/Generated/overworld_location_names.asm",
        ]
        self.asm_sources_loaded = [str(p.relative_to(self.root)) for p in asm_sources if p.is_file()]
        self.asm_tables = _parse_asm_name_tables(asm_sources)
        self.glossary_path = self.root / "Docs/Technical/terminology_glossary.md"
        self.glossary_notes = _parse_glossary_deprecated_terms(self.glossary_path)

    def resolve_room(self, room_raw: str | int) -> dict[str, Any]:
        rid = parse_id(room_raw)
        rid_hex = f"0x{rid:02X}" if rid <= 0xFF else f"0x{rid:03X}"
        matches: list[dict[str, Any]] = []

        for dkey, dval in self.loc_reg.get("dungeons", {}).items():
            rooms = dval.get("rooms", {})
            for rkey, rinfo in rooms.items():
                if parse_id(rkey) == rid:
                    meta_block = self.dungeon_meta.get(dkey, {})
                    meta_room = meta_block.get("rooms", {}).get(rkey) or meta_block.get("rooms", {}).get(rid_hex)
                    matches.append(
                        {
                            "dungeon_id": dkey,
                            "dungeon_name": dval.get("name"),
                            "room_hex": rkey,
                            "room_name": rinfo.get("name"),
                            "floor": rinfo.get("floor"),
                            "is_entrance": bool(rinfo.get("is_entrance")),
                            "metadata": meta_room,
                        }
                    )

        # Also check shrines/fortress/caves/houses/special rooms in location_registry if present
        special_hits: list[dict[str, Any]] = []
        for group_name in ("shrines", "fortress", "caves", "special", "houses", "fairy_fountains"):
            for skey, sval in self.loc_reg.get(group_name, {}).items():
                if not isinstance(sval, dict):
                    continue
                matched_room = False
                try:
                    if sval.get("room") is not None and parse_id(sval["room"]) == rid:
                        matched_room = True
                    elif sval.get("entrance_room") is not None and parse_id(sval["entrance_room"]) == rid:
                        matched_room = True
                    elif isinstance(sval.get("rooms"), list) and any(r is not None and parse_id(r) == rid for r in sval["rooms"]):
                        matched_room = True
                    elif isinstance(sval.get("rooms"), dict) and any(r is not None and parse_id(r) == rid for r in sval["rooms"]):
                        matched_room = True
                except (ValueError, TypeError):
                    pass
                if matched_room:
                    special_hits.append({"group": group_name, "id": skey, "name": sval.get("name"), "ow_screen": sval.get("ow_screen")})

        disambiguation = None
        if rid == 0xD6:
            disambiguation = "Room 0xD6 is D7_dragon_ship Entrance — distinct from dungeon ID 'D6' (D6_goron_mines, room 0x98, OW 0x36)."

        return {
            "kind": "room",
            "query": str(room_raw),
            "room_id": rid,
            "room_hex": rid_hex,
            "matches": matches,
            "interior_matches": special_hits,
            "disambiguation": disambiguation,
            "asm_sources_loaded": self.asm_sources_loaded,
        }

    def resolve_map(self, map_raw: str | int) -> dict[str, Any]:
        mid = parse_id(map_raw)
        mid_hex = f"0x{mid:02X}"

        ow = self.loc_reg.get("overworld_areas", {})
        worlds = self.loc_reg.get("worlds", {})
        if mid < 0x40:
            world_key = "light_world"
            world_domain = "Kalyxo (Light World)"
            lookup_hex = f"0x{mid:02X}"
            ow_name = ow.get("light_world", {}).get(lookup_hex)
        elif mid < 0x80:
            world_key = "dark_world"
            world_domain = "Eon Abyss (Dark World / GBC)"
            lookup_hex = f"0x{mid - 0x40:02X}"
            ow_name = ow.get("dark_world", {}).get(lookup_hex) or ow.get("dark_world", {}).get(mid_hex)
        else:
            world_key = "special_overworld"
            world_domain = "Special Overworld (Lyra Sea / Sky / Tail Maps)"
            lookup_hex = mid_hex
            ow_name = None
            lyra_areas = worlds.get("lyra_sea", {}).get("areas", {})
            if isinstance(lyra_areas, dict):
                ow_name = lyra_areas.get(mid_hex)

        # Cross-check dungeons, shrines, fortress, caves on this overworld map
        dungeon_links: list[dict[str, Any]] = []
        for group_name in ("dungeons", "shrines", "fortress", "caves", "special", "houses"):
            for dkey, dval in self.loc_reg.get(group_name, {}).items():
                if not isinstance(dval, dict):
                    continue
                ow_m = dval.get("ow_screen") or dval.get("overworld_area") or dval.get("overworld_map")
                if ow_m is not None:
                    try:
                        if parse_id(ow_m) == mid:
                            dungeon_links.append(
                                {
                                    "group": group_name,
                                    "id": dkey,
                                    "name": dval.get("name"),
                                    "entrance_room": dval.get("entrance_room") or dval.get("room"),
                                }
                            )
                    except ValueError:
                        pass

        # Fallback ASM OverworldLocationNames / DarkWorldLocationNames index if needed
        asm_names = self.asm_tables.get("OverworldLocationNames", [])[:64]
        asm_dw_names = self.asm_tables.get("DarkWorldLocationNames", [])[:64]
        asm_name = None
        if mid < len(asm_names):
            asm_name = asm_names[mid]
        elif 0x40 <= mid < 0x80 and (mid - 0x40) < len(asm_dw_names):
            asm_name = asm_dw_names[mid - 0x40]

        return {
            "kind": "map",
            "query": str(map_raw),
            "map_id": mid,
            "map_hex": mid_hex,
            "world_key": world_key,
            "world_domain": world_domain,
            "registry_lookup_hex": lookup_hex,
            "registry_name": ow_name,
            "asm_name": asm_name,
            "dungeon_links": dungeon_links,
            "asm_sources_loaded": self.asm_sources_loaded,
        }

    def lint_file(self, path: Path) -> dict[str, Any]:
        text = path.read_text(encoding="utf-8", errors="replace")
        findings: list[dict[str, Any]] = []
        for lineno, line in enumerate(text.splitlines(), 1):
            for rule in STATIC_LINT_RULES:
                for m in rule["pattern"].finditer(line):
                    # Check if D6 ambiguity is already disambiguated on the same line
                    if rule["id"] == "AMBIGUOUS_D6_VS_ROOM_D6":
                        lower_line = line.lower()
                        if "d6_goron_mines" in lower_line or "goron mines" in lower_line or "room 0xd6" in lower_line or "d7_dragon_ship" in lower_line:
                            continue
                    if rule["id"] == "AMBIGUOUS_DRAGON_SHIP":
                        lower_line = line.lower()
                        if "d7_dragon_ship" in lower_line or "0x38" in lower_line or "0x39" in lower_line or "0xd6" in lower_line:
                            continue
                    findings.append(
                        {
                            "severity": rule["severity"],
                            "rule": rule["id"],
                            "file": str(path),
                            "line": lineno,
                            "col": m.start() + 1,
                            "token": m.group(0),
                            "message": rule["message"],
                            **({"replacement": rule["replacement"]} if "replacement" in rule else {}),
                        }
                    )
        return {
            "file": str(path),
            "finding_count": len(findings),
            "warning_count": sum(1 for f in findings if f["severity"] == "warning"),
            "findings": findings,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2], help="Repo root")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_res = sub.add_parser("resolve", help="Resolve a room or overworld map ID to canonical Oracle names")
    grp = p_res.add_mutually_exclusive_group(required=True)
    grp.add_argument("--room", help="Dungeon room ID (e.g. 0xD6, $D6, 214)")
    grp.add_argument("--map", dest="map_id", help="Overworld map ID (e.g. 0x36, 0x4F, 0x87)")
    p_res.add_argument("--json", action="store_true", help="Emit JSON output")

    p_lint = sub.add_parser("lint", help="Lint a file for ambiguous or deprecated Oracle names")
    p_lint.add_argument("file", type=Path, help="File path to lint")
    p_lint.add_argument("--json", action="store_true", help="Emit JSON output")
    p_lint.add_argument("--strict", action="store_true", help="Exit non-zero if any warnings are found")

    args = parser.parse_args(argv)
    reg = NameRegistry(args.root.resolve())

    if args.cmd == "resolve":
        res = reg.resolve_room(args.room) if args.room is not None else reg.resolve_map(args.map_id)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            if res["kind"] == "room":
                print(f"Room {res['room_hex']}: {len(res['matches'])} dungeon match(es)")
                for m in res["matches"]:
                    print(f"  - {m['dungeon_id']} ({m['dungeon_name']}): {m['room_name']} [{m['floor']}]")
                if res["disambiguation"]:
                    print(f"  NOTE: {res['disambiguation']}")
            else:
                print(
                    f"Map {res['map_hex']} [{res['world_domain']}]: "
                    f"registry={res['registry_name']} asm={res['asm_name']}"
                )
        return 0

    if args.cmd == "lint":
        rep = reg.lint_file(args.file)
        if args.json:
            print(json.dumps(rep, indent=2))
        else:
            print(f"{rep['file']}: {rep['finding_count']} finding(s) ({rep['warning_count']} warning(s))")
            for f in rep["findings"]:
                print(f"  {f['file']}:{f['line']}:{f['col']} [{f['severity'].upper()}] {f['rule']}: {f['message']}")
        if args.strict and rep["warning_count"] > 0:
            return 1
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
