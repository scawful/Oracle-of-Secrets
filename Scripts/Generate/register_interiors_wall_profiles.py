#!/usr/bin/env python3
"""Register/update Wing 1-4 interior profiles & room groups in wall_profiles.json safely."""
from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WP_PATH = REPO / "Dungeons/Data/wall_profiles/wall_profiles.json"
KITS_DIR = REPO / "Dungeons/Data/kits"
WORDS_DIR = REPO / "Dungeons/Data/wall_profiles"

ABYSS_FORBIDDEN = {"01F", "102", "107", "122", "10E", "114", "11E", "124"}

EXISTING_GROUP_UPDATES: dict[str, str] = {
    "hall_of_secrets_timber": "hos_timber_a",
    "kalyxo_regional_caves": "kalyxo_regional_caves",
    "kalyxo_regional_caves_p02": "kalyxo_regional_caves_p02",
    "kalyxo_regional_caves_p0e": "kalyxo_regional_caves_p0e",
}

NEW_INTERIOR_PROFILES: list[tuple[str, str]] = [
    ("hos_nexus_020", "hos_nexus_020"),
    ("kalyxo_caves_ice_slate", "kalyxo_caves_ice_slate"),
    ("frostpeak_caves", "frostpeak_caves"),
    ("kalyxo_fairy_fountain", "kalyxo_fairy_fountain"),
    ("graveyard_cavern", "graveyard_cavern"),
    ("lw_houses_timber", "lw_houses_timber"),
    ("lw_ranch_timber", "lw_ranch_timber"),
    ("lw_fortune_smith_timber", "lw_fortune_smith_timber"),
    ("zora_jabu_chambers", "zora_jabu_chambers"),
    ("goron_storage", "goron_storage"),
    ("triforce_sanctuary", "triforce_sanctuary"),
]


def _kit_rooms(kit_id: str) -> list[str]:
    doc = json.loads((KITS_DIR / f"{kit_id}.kit.json").read_text(encoding="utf-8"))
    rooms = [str(r).upper().zfill(3) for r in doc["rooms"]]
    overlap = ABYSS_FORBIDDEN & set(rooms)
    assert not overlap, f"{kit_id} claims Abyss-forbidden rooms: {sorted(overlap)}"
    return rooms


def main() -> None:
    wp = json.loads(WP_PATH.read_text(encoding="utf-8"))
    profiles: list[dict] = wp["profiles"]
    groups: list[dict] = wp["groups"]
    abyss_snapshot = [json.dumps(g, sort_keys=True) for g in groups if str(g["name"]).startswith("abyss_gbc_")]

    by_name = {p["name"]: p for p in profiles}
    next_id = max(p["id"] for p in profiles) + 1

    for pname, kname in NEW_INTERIOR_PROFILES:
        words_file = f"{pname}.words.json"
        assert (WORDS_DIR / words_file).is_file(), f"Missing {words_file}"
        assert (KITS_DIR / f"{kname}.kit.json").is_file(), f"Missing {kname}.kit.json"
        if pname in by_name:
            by_name[pname]["words"] = words_file
            by_name[pname]["kit"] = kname
        else:
            entry = {"id": next_id, "name": pname, "words": words_file, "kit": kname}
            profiles.append(entry)
            by_name[pname] = entry
            next_id += 1

    # Also ensure existing kalyxo_p02 / p0e point to their exact words files if desired or valid
    for pname in ("hos_timber_a", "kalyxo_regional_caves", "kalyxo_regional_caves_p02", "kalyxo_regional_caves_p0e"):
        assert pname in by_name
        wpath = WORDS_DIR / by_name[pname]["words"]
        assert wpath.is_file(), f"Missing {wpath}"

    groups_by_name = {g["name"]: g for g in groups}
    for gname, kname in EXISTING_GROUP_UPDATES.items():
        assert gname in groups_by_name, f"Expected group {gname} missing"
        groups_by_name[gname]["rooms"] = _kit_rooms(kname)

    for pname, kname in NEW_INTERIOR_PROFILES:
        rooms = _kit_rooms(kname)
        if pname in groups_by_name:
            groups_by_name[pname]["profile"] = pname
            groups_by_name[pname]["kind"] = "room_group"
            groups_by_name[pname]["rooms"] = rooms
        else:
            groups.append({
                "name": pname,
                "kind": "room_group",
                "profile": pname,
                "rooms": rooms,
            })

    # Verify zero collisions & strict 1..N IDs
    ids = sorted(p["id"] for p in profiles)
    assert ids == list(range(1, len(profiles) + 1)), f"Non-contiguous IDs: {ids}"
    seen_rooms: dict[int, str] = {}
    for g in groups:
        for r in g["rooms"]:
            rid = int(r, 16)
            assert rid not in seen_rooms, f"Room ${rid:03X} in both {seen_rooms[rid]} and {g['name']}"
            seen_rooms[rid] = g["name"]
    assert [json.dumps(g, sort_keys=True) for g in groups if str(g["name"]).startswith("abyss_gbc_")] == abyss_snapshot

    WP_PATH.write_text(json.dumps(wp, indent=2) + "\n", encoding="utf-8")
    print(f"[ok] Updated wall_profiles.json: {len(profiles)} profiles, {len(groups)} groups, {len(seen_rooms)} claimed rooms")


if __name__ == "__main__":
    main()
