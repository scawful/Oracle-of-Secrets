"""Read-only Oracle campaign observations and source-backed objective candidates."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

GRAPH_PATH = Path(__file__).resolve().parents[2] / "Data/graphs/progression_graph.json"
OBSERVER_SCHEMA = "oracle.campaign-observer.v1"

# Core/sram.asm. Only stable values with a documented gameplay meaning are decoded.
FLAGS = {
    "entrance": 0x7E010E, "part00": 0x7EF30F, "intro_state": 0x7EF39E,
    "story": 0x7EF3D6, "story2": 0x7EF3C6, "pendants": 0x7EF374,
    "maku_tree": 0x7EF3D4, "eon_owl": 0x7EF3A7, "sky_soaring": 0x7EF3B2,
    "map_icon": 0x7EF3C7, "follower": 0x7EF3CC,
    "link_state": 0x7E005D,  # Live player action, including the $0C ledge jump.
    "current_form": 0x7E02B2,  # Minish is $05, including transformations earned at stumps.
    "woods_combo": 0x7E1CF7,  # Lost Woods counts correct exits before it scrolls the map.
}
ITEMS = {
    "bow": (0x7EF340, range(1, 5)), "boomerang": (0x7EF341, (1, 2)),
    "hookshot": (0x7EF342, (1, 2)), "mushroom": (0x7EF344, (1,)),
    "magic_powder": (0x7EF344, (2,)), "fire_rod": (0x7EF345, (1,)),
    "ice_rod": (0x7EF346, (1,)), "zora_mask": (0x7EF347, (1,)),
    "deku_mask": (0x7EF349, (1,)), "lamp": (0x7EF34A, (1,)),
    "hammer": (0x7EF34B, (1,)), "ocarina": (0x7EF34C, range(1, 8)),
    "feather": (0x7EF34D, (1,)), "book_of_secrets": (0x7EF34E, (1,)),
    "somaria": (0x7EF350, (1,)), "mirror": (0x7EF353, (2,)),
    "power_glove": (0x7EF354, (1, 2)), "flippers": (0x7EF356, (1,)),
    "moon_pearl": (0x7EF357, (1,)), "wolf_mask": (0x7EF358, (1,)),
    "sword": (0x7EF359, range(1, 5)), "shield": (0x7EF35A, range(1, 4)),
    "bombchu": (0x7EF3AD, (1,)), "byrna": (0x7EF3AC, (1,)),
}
PENDANTS = {1: "Wisdom", 2: "Power", 4: "Courage"}
ACTIVE_MODULES = (0x07, 0x09, 0x0B)
CREDITS_END = 0x26
POST_CREDITS = (
    "The staff roll initializes a save at $0EBCD9 with SavedWorld $40. "
    "The b68 terminal credits vector at $0E986C points to $0EC41A, which loops "
    "to Credits_DrawTheEnd. The ending and a later playable cleared file require "
    "separate runtime evidence. The current graph has no clear-file flag contract."
)


@lru_cache(maxsize=1)
def progression_graph() -> dict:
    graph = json.loads(GRAPH_PATH.read_text(encoding="utf-8"))
    if graph.get("schema_version") != 1:
        raise ValueError("Unsupported campaign progression graph schema")
    return graph


D4_POT_TILES = {0x38: (11, 36), 0x46: (45, 54)}


def read_d4_pot_item(rom: bytes, room: int = 0x38) -> int | None:
    """Decode the exact item RevealPotItem selects for the room's surveyed pot."""
    if room not in D4_POT_TILES:
        return None
    tx, ty = D4_POT_TILES[room]
    # $01:E6C1 loads the room pointer; $01:E6C7 supplies its data bank.
    if len(rom) <= 0xE6C9 or rom[0xE6C1:0xE6C5] != bytes.fromhex("bf 69 db 01"):
        return None
    if rom[0xE6C7] != 0xA9 or rom[0xE6C9] != 0:
        return None
    bank = rom[0xE6C8] & 0x7F
    table = 0xDB69 + 2 * room
    ptr = int.from_bytes(rom[table:table + 2], "little")
    if bank >= 0x7E or ptr < 0x8000:
        return None
    end = min(len(rom), (bank + 1) * 0x8000)
    for offset in range(bank * 0x8000 + (ptr - 0x8000), end - 2, 3):
        position = int.from_bytes(rom[offset:offset + 2], "little")
        if position == 0xFFFF:
            break
        if position & 0x7FFF == (ty * 64 + tx) * 2:
            return rom[offset + 2]
    return None


def capture_d4_observer(read8) -> dict:
    """Native measurements used by the D4 replay check (no scenario probe aliases)."""
    result = {name: read8(ITEMS[name][0]) for name in ("flippers", "hookshot")}
    result.update(mask_owned=read8(ITEMS["zora_mask"][0]), glove=read8(ITEMS["power_glove"][0]),
                  current_form=read8(FLAGS["current_form"]), diving=read8(0x7E0AAB),
                  small_keys=read8(0x7EF36F), protector=read8(0x7EF302),
                  carrying=read8(0x7E0308))
    room = read8(0x7E00A0) | read8(0x7E00A1) << 8
    if room in D4_POT_TILES:
        tx, ty = D4_POT_TILES[room]
        result.update(pot_tile=[tx, ty], pot_attr=read8(0x7F2000 + ty * 64 + tx), key_at_pot=False)
        if room == 0x46:
            result.update(warden_present=False, protector_healing=False)
        for slot in range(16):
            state = read8(0x7E0DD0 + slot)
            if not state:
                continue
            kind = read8(0x7E0E20 + slot)
            if room == 0x46 and kind == 0x11 and read8(0x7E0E30 + slot) == 3:
                result["warden_present"] = True  # Includes the death poof.
            if room == 0x46 and kind == 0xB8 and read8(0x7E0E30 + slot) == 2 and read8(0x7E0D80 + slot) == 1:
                # D4Zora_ProtectorMain entered Healing after consuming SongFlag 1.
                result["protector_healing"] = True
            if kind == 0xE4 and state == 9:
                x = read8(0x7E0D10 + slot) | (read8(0x7E0D30 + slot) << 8)
                y = read8(0x7E0D00 + slot) | (read8(0x7E0D20 + slot) << 8)
                if abs((x % 512) - 8 * tx) <= 16 and abs((y % 512) - 8 * ty) <= 16:
                    result["key_at_pot"] = True
    return result


def capture_observer(runtime) -> dict:
    """Read SRAM/WRAM only. This sidecar is never a blind player's perception."""
    cache = {address: runtime.u8(address) for address in set(
        (*FLAGS.values(), *(address for address, _ in ITEMS.values()))
    )}
    return {
        "schema": OBSERVER_SCHEMA,
        "flags": {name: cache[address] for name, address in FLAGS.items()},
        "inventory": {
            name: cache[address] for name, (address, valid) in ITEMS.items() if cache[address] in valid
        },
        "supplies": {
            "rupees": runtime.u16(0x7EF360),
            "bombs": runtime.u8(0x7EF343),
            "arrows": runtime.u8(0x7EF377),
            "bombchu_ammo": runtime.u8(0x7EF3B0),
        },
        "health": runtime.u8(0x7EF36D),
        "max_health": runtime.u8(0x7EF36C),
        "resources": {"magic": runtime.u8(0x7EF36E), "small_keys": runtime.u8(0x7EF36F),
                      "heart_pieces": runtime.u8(0x7EF36B),
                      "big_key_bits": runtime.u16(0x7EF366), "map_bits": runtime.u16(0x7EF368),
                      "compass_bits": runtime.u16(0x7EF364)},
        "finale_fight": runtime.u8(0x7E1EA6),  # Core/symbols.asm, volatile.
        "breach_event": runtime.u8(0x7EF2CB) & 0x20,  # FinaleBreach_IsUnlocked.
    }


def observer(capture: dict) -> dict:
    data = capture.get("observer")
    return data if isinstance(data, dict) and data.get("schema") == OBSERVER_SCHEMA else {}


def settled(capture: dict) -> bool:
    state = capture.get("state", {})
    return (state.get("module") in ACTIVE_MODULES and state.get("sub") == 0
            and state.get("bright_q", 0x0F) == 0x0F)


def objective(id_: str, title: str, evidence: str, kind: str = "candidate", **details) -> dict:
    return {"id": id_, "title": title, "kind": kind, "evidence": evidence, **details}


def suggest(capture: dict) -> dict:
    """Return current chapter, objective candidates and observed inventory without choosing inputs."""
    state = capture.get("state", {})
    observed = observer(capture)
    module = state.get("module")
    game_state = state.get("game_state")
    crystals = state.get("crystals")
    flags = observed.get("flags", {})
    inventory = observed.get("inventory", {})
    story = flags.get("story", 0)
    story2 = flags.get("story2", 0)
    timeline = progression_graph()["dungeon_item_timeline"]
    completed = [key for key, data in timeline.items()
                 if crystals is not None and crystals & int(data["crystal_bit"], 16)]
    objectives = []
    unlocks = []
    warnings = ["Objective locations and markers are planning evidence. Local route geometry, "
                "equipment checks, and room transitions remain unverified."]
    if not observed:
        warnings.append("Observer sidecar absent. Inventory and additional flags are unknown.")

    def dungeon(index: int, evidence: str, kind: str = "candidate") -> dict:
        key = next(key for key in timeline if key.startswith(f"D{index}_"))
        entry = timeline[key]
        return objective(key, entry["name"], evidence, kind,
                         overworld_map=entry["overworld_map"], entrance_room=entry["entrance_room"])

    if module == 0x1A:
        stage = "credits_end" if state.get("sub") == CREDITS_END else "credits"
        if stage == "credits":
            objectives.append(objective("credits_end", "Observe the credits to The End",
                                        "Module $1A is active.", "measured_phase"))
        warnings.append(POST_CREDITS)
    elif module == 0x19:
        stage = "ending"
        objectives.append(objective("credits", "Observe the ending through the credits",
                                    "Module $19 is the Triforce room ending sequence.", "measured_phase"))
    elif module in (0x00, 0x01, 0x04, 0x05, 0x14, 0x1B):
        stage = "file_setup"
        objectives.append(objective("enter_play", "Enter the game through File Select",
                                    "The current module is a title, attract, or file menu."))
    elif module == 0x12:
        stage = "game_over"
        objectives.append(objective("recover", "Choose how to continue from Game Over",
                                    "Module $12 is active.", "measured_phase"))
    elif game_state is None or crystals is None:
        stage = "unknown"
        warnings.append("Game state or crystal bits are unavailable.")
    elif game_state == 0 or (game_state == 1 and observed and not story2 & 0x04):
        stage = "Part0_Intro"
        if not flags.get("follower") and not story2 & 0x01:
            objectives.append(objective("impa_beach", "Meet Impa on Loom Beach",
                                        "Loom Beach uses parent area $33. The informed player checks the selected ROM’s occupied spawn cell.", overworld_map="0x33"))
        objectives.append(objective("part0_route", "Follow the village route toward Farore",
                                    "The graph records interior route rooms $FE and $FD."))
        unlocks.append({"id": "intro_maps", "kind": "graph_candidate",
                        "areas": progression_graph()["phase0_invariants"]["allowed_intro_maps"]})
    elif not story & 0x02 and not crystals and (game_state <= 2 or story2 & 0x04):
        stage = "Post_Kydrog"
        objectives.append(objective("abyss_opening", "Follow the Abyss opening and return to the Maku Tree",
                                    "The Hall of Secrets flag is unset or unavailable. "
                                    "The guide records the Pearl and Forest of Dreams equipment beats."))
    elif not crystals & 0x02:
        stage = "D1"
        objectives.append(dungeon(1, "The first essence is absent.", "marker_candidate"))
    elif not crystals & 0x10:
        stage = "Post_D1"
        if "ocarina" in inventory:
            objectives.append(dungeon(2, "Ocarina is observed. The map marker reader checks this slot.",
                                      "marker_candidate"))
        else:
            objectives.append(objective("ocarina", "Investigate the ranch curse and Ocarina lead",
                                        "The first essence is present. Ocarina ownership is absent or unknown."))
        if "deku_mask" not in inventory:
            objectives.append(objective("healing", "Investigate the Mask Salesman and withered Deku Scrub",
                                        "The quest guide places the Healing and Deku Mask beats before D2."))
    elif not crystals & 0x40:
        stage = "Post_D2"
        objectives.append(dungeon(3, "D2 essence is present. The map marker reader reveals D3.",
                                  "marker_candidate"))
    elif crystals & 0x77 != 0x77:
        stage = "D4_D5_D6"
        for index, bit in ((4, 0x20), (5, 0x04), (6, 0x01)):
            if not crystals & bit:
                objectives.append(dungeon(index, "D3 essence is present. The map reader reveals "
                                          "this unfinished dungeon in parallel.", "marker_candidate"))
        if observed and not flags.get("pendants", 0) & 0x01:
            objectives.append(objective("wisdom", "Investigate the Shrine of Wisdom",
                                        "The guide places Wisdom and Flippers before D4."))
        if "power_glove" not in inventory:
            objectives.append(objective("power", "Investigate the Shrine of Power",
                                        "The guide places Power Glove in the shrine before D6."))
    elif not crystals & 0x08:
        stage = "D7"
        objectives.append(dungeon(7, "The map marker reader requires all first six essences ($77).",
                                  "marker_candidate"))
    elif game_state < 3:
        stage = "Post_D7"
        objectives.append(objective("farore_rescue", "Resolve the Farore rescue",
                                    "The D7 essence is present. GameState $03 is not observed."))
    elif not crystals & 0x80:
        stage = "Post_D7_Rescue"
        if observed and not flags.get("pendants", 0) & 0x04:
            objectives.append(objective("courage", "Investigate the Shrine of Courage",
                                        "The quest guide places Courage after D7 and requires Somaria."))
        objectives.append(dungeon(8, "GameState $03 and D7 essence are present. The Sky route "
                                  "still depends on its entrance and item checks."))
    else:
        stage = "Post_D8"
        if crystals == 0xFF and not flags.get("maku_tree", 0) & 0x02 and not story & 0x80:
            objectives.append(objective("maku_seed", "Return to the Maku Tree for the Maku Seed",
                                        "All eight essence bits are set. The Maku Tree grant checks $FF."))
        if flags.get("maku_tree", 0) & 0x02 or story & 0x80 or observed.get("breach_event"):
            unlocks.append({"id": "finale_breach", "kind": "gate_condition_met",
                            "areas": ["0x0B", "0x4B"]})
            objectives.append(objective("finale_breach", "Investigate the Fortress and finale breach",
                                        "A FinaleBreach_IsUnlocked input is present.", "gate_condition_met"))
        if story & 0x80:
            objectives.append(objective("finale", "Investigate the volcano finale",
                                        "The Fortress completion bit is present."))
        warnings.append("The D8 essence records the D8 prize state. Credits and a cleared file "
                        "require their own observations.")

    if settled(capture) and observed:
        if (game_state is not None and game_state >= 2 and state.get("saved_world") == 0
                and flags.get("follower") == 0 and story2 & 0x84 != 0x80
                and (crystals or 0) & 0x40):
            unlocks.append({"id": "kalyxo_ferry", "kind": "persistent_gate_conditions_met",
                            "areas": ["0x30"],
                            "evidence": "Boat_TravelBlocked SRAM predicates are met. "
                                        "Facing, movement state, endpoint binding and deck geometry remain unverified."})
        if flags.get("sky_soaring") == 0xA5:
            unlocks.append({"id": "sky_soaring_pin", "kind": "gate_condition_met",
                            "areas": ["0x8C"], "evidence": "SkySoaringLearned is $A5."})
    unlocks.extend({"id": entry["id"], "kind": entry["kind"], "areas": [entry["overworld_map"]],
                    "evidence": entry["evidence"]} for entry in objectives
                   if entry["kind"] == "marker_candidate")
    if game_state in (3, 4) and crystals is not None and crystals & 0x7F != 0x7F:
        warnings.append("The game state and first seven prize bits do not match the documented "
                        "route order. Treat this save as independent progression evidence.")

    return {
        "stage": stage,
        "objectives": objectives,
        "unlocks": unlocks,
        "inventory": dict(inventory),
        "completed_crystal_bits": completed,
        "observed_pendants": [name for bit, name in PENDANTS.items() if flags.get("pendants", 0) & bit],
        "warnings": warnings,
    }


def location(capture: dict) -> tuple[str, int] | None:
    if not settled(capture):
        return None
    state = capture["state"]
    if state.get("module") == 0x07 and state.get("indoors"):
        return ("room", state["room"])
    if state.get("module") in (0x09, 0x0B) and not state.get("indoors"):
        return ("area", state["area"])
    return None


def observed_changes(before: dict, after: dict) -> list[dict]:
    """Report changed sampled values without attributing them to an input."""
    old, new = before["state"], after["state"]
    left, right = observer(before), observer(after)
    changes = []
    if "crystals" in old and "crystals" in new:
        rising = new["crystals"] & ~old["crystals"]
        if rising:
            changes.append({"event": "crystal_bits_set", "mask": rising})
    old_flags, new_flags = left.get("flags", {}), right.get("flags", {})
    for flag, event in (("current_form", "form_changed"), ("woods_combo", "woods_combo_changed")):
        if (flag == "woods_combo" and not any(
                state.get("indoors") == 0 and state.get("area") == 0x29 for state in (old, new))):
            continue
        if flag in old_flags and flag in new_flags and old_flags[flag] != new_flags[flag]:
            changes.append({"event": event, "previous": old_flags[flag], "current": new_flags[flag]})
    for key, mask in (("pendants", 0x07), ("maku_tree", 0x02), ("story", 0x80), ("part00", 0x1F)):
        if key in old_flags and key in new_flags:
            rising = new_flags[key] & ~old_flags[key] & mask
            if rising:
                changes.append({"event": f"{key}_bits_set", "mask": rising})
    if ("maku_tree" in old_flags and "maku_tree" in new_flags
            and new_flags["maku_tree"] & ~old_flags["maku_tree"] & 1):
        changes.append({"event": "maku_first_meeting"})
    if "max_health" in left and "max_health" in right and left["max_health"] != right["max_health"]:
        changes.append({"event": "max_health_changed",
                        "previous": left["max_health"], "current": right["max_health"]})
    if ("follower" in old_flags and "follower" in new_flags
            and old_flags["follower"] != new_flags["follower"]):
        changes.append({"event": "follower_changed",
                        "previous": old_flags["follower"], "current": new_flags["follower"]})
    if "inventory" in left and "inventory" in right:
        acquired = sorted(right["inventory"].keys() - left["inventory"].keys())
        if acquired:
            changes.append({"event": "inventory_slots_set", "items": acquired})
    old_stocks, new_stocks = left.get("supplies", {}), right.get("supplies", {})
    gains = {name: value - old_stocks[name] for name, value in new_stocks.items()
             if name in old_stocks and value > old_stocks[name]}
    if gains:
        changes.append({"event": "supply_balances_increased", "gains": gains})
    return changes


def episode_metrics(run: dict) -> dict:
    """Summarize captured state changes inside one episode."""
    initial = run.get("initial")
    captures = [initial] if initial else []
    captures.extend(step["after"] for step in run["steps"] if step.get("after") is not None)
    events = []
    metrics = {"position_delta": 0, "location_changes": 0, "hp_lost": 0, "hp_recovered": 0,
               "game_over_entries": 0, "observer_pairs": 0, "follower_changes": 0,
               "part00_changes": 0, "loot_observations": 0, "events": events}
    previous_settled = location(initial) if initial else None
    for before, after in zip(captures, captures[1:]):
        old, new = before["state"], after["state"]
        old_location, new_location = location(before), location(after)
        if new_location is not None:
            if previous_settled is not None and previous_settled != new_location:
                metrics["location_changes"] += 1
            previous_settled = new_location
        if old_location and old_location == new_location:
            metrics["position_delta"] += abs(new["x"] - old["x"]) + abs(new["y"] - old["y"])
        changes = []
        if old.get("module") != 0x12 and new.get("module") == 0x12:
            metrics["game_over_entries"] += 1
            changes.append({"event": "game_over"})
        old_observer, new_observer = observer(before), observer(after)
        if "health" in old_observer and "health" in new_observer and old_location and new_location:
            metrics["observer_pairs"] += 1
            delta = new_observer["health"] - old_observer["health"]
            metrics["hp_lost"] += max(0, -delta)
            metrics["hp_recovered"] += max(0, delta)
        changes.extend(observed_changes(before, after))
        if (old.get("module"), old.get("sub")) != (0x1A, CREDITS_END) and (
                new.get("module"), new.get("sub")) == (0x1A, CREDITS_END):
            changes.append({"event": "credits_terminal"})
        if old.get("module") != 0x1A and new.get("module") == 0x1A:
            changes.append({"event": "credits_entered"})
        categories = {change["event"] for change in changes}
        metrics["follower_changes"] += int("follower_changed" in categories)
        metrics["part00_changes"] += int("part00_bits_set" in categories)
        metrics["loot_observations"] += int(bool(
            categories & {"inventory_slots_set", "supply_balances_increased"}))
        events.extend({**change, "frame": after["frame"], "before": before, "capture": after}
                      for change in changes)
    return metrics
