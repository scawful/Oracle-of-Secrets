#!/usr/bin/env python3
"""Evaluate a single source-backed D4 claim against native replay observations."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

if __package__:
    from .progression_intent import load_d4_intent
else:
    from progression_intent import load_d4_intent

# Pre-route-schema LakeSnes controls, indexed by SHA256 of canonical JSON.
# The two historically identical-looking dry pickups came from different builds.
# See Tests/progression/d4_controls/README.md for their independent attribution.
DRY_CONTROLS = {
    "c36c40199a0deea4ef354a68f57b3fb69df04f2e17f0d6ec9fb39598c2fdc892":
        "8184e18789c827fb1e37e472909eea89290007b1aec95a9865e02436c54124a4",
    "abc66ed08877fa72970178cd2d21707f257edd364c96621f26cae5926951b82e":
        "d546d0d33fcb9baeeea1ad5e428cb3e71b5b3cffdf1fc865a3e9faac0879da62",
}
SURFACE_CONTROL = "849559656fdd73e5f6e2307d420040f338a6ad8bd267e1c9f7ae9a161b32e521"

def verdict(status, reason):
    return {"status": status, "reason": reason}


class Unverified(ValueError):
    """The receipt does not establish the requested gameplay claim."""


def require(condition, reason):
    if not condition:
        raise Unverified(reason)


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def controls(check_id, spec, rom, receipt):
    signature = hashlib.sha256(json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if signature in DRY_CONTROLS:
        require(DRY_CONTROLS[signature] == rom, "legacy receipt belongs to another cartridge")
        require(check_id == "pre_mask_w0", "assisted W0 branch does not prove this route")
        contact = receipt["rm0038_key_pot_dry"]
        require(receipt["rm0038_W0_entry_xy"][1] == spec["entry_local_y"] and
                contact["link_state_5d"] == 0 and contact["xy"] == [88, 264],
                "missing recorded W0 contact")
        delta = receipt["rm0038_keys_after_pot"]  # The audited starting inventory had zero.
        require(delta == 1 and delta != spec["small_keys_delta"], "dry pickup was not observed")
        return verdict("failed", "Unmasked Link used W0, lifted the dry pot at (11,36) and collected its Small Key.")
    if signature == SURFACE_CONTROL:
        require(check_id == "pre_mask_surface" and receipt["rom_sha256"] == rom,
                "cold surface replay belongs to another claim or cartridge")
        require(receipt["d4_pot_item"] == spec["pot_item"], "unexpected item in the cold control")
        rows = receipt["contact"]
        start = rows[0]["before"]
        require(rows[0]["button"] == "A" and rows[0]["frames"] > 0 and start["facing"] == 2
                and abs(start["x"] - spec["pot_tile"][0] * 8) <= 8
                and -24 <= start["y"] - spec["pot_tile"][1] * 8 <= 0,
                "missing surface lift contact")
        prev = start
        for row in rows:
            end = row["after"]
            require(row["before"] == prev and end["frame"] - prev["frame"] == row["frames"],
                    "discontinuous cold tape")
            for sample in (prev, end):
                require((sample["room"], sample["state"], sample["plane"]) == (spec["room"], 4, 1)
                        and sample["mask"] == spec["mask_owned"] and sample["diving"] == spec["diving"]
                        and first_kit(sample) and sample["key_at_pot"] is False
                        and sample["form"] == sample["carrying"] == sample["room_flags"] == sample["protector"] == 0
                        and 0x70 <= sample["pot_attr"] <= 0x7F
                        and sample["keys"] - start["keys"] == spec["small_keys_delta"],
                        "surface pot, inventory or prerequisites changed")
            prev = end
        require(prev["frame"] == receipt["frames"] and prev["frame"] - start["frame"] >= 24,
                "surface attempt ended too early")
        return verdict("passed", "Cold tape reproduced the full state. A over the submerged pot left the key count at zero.")
    return None


def earned_operations(target, rom):
    route = target["route"]
    require(route["schema"] == "oos.replay_route.v1", "missing runner-derived route")
    seed = route["seed"]
    require(seed["provenance"] == route["start_provenance"] == route["end_provenance"] == "natural",
            "assisted or unknown ancestry")
    require(seed["rom_sha256"] == rom and digest(seed["bookmark_sha256"]),
            "seed does not identify its bookmark and exact cartridge")
    ops = route["operations"]
    require(isinstance(ops, list) and ops, "no observed operations")
    if ops[0]["kind"] == "restore":
        restore = ops[0]
        require(restore["provenance"] == "natural" and digest(seed["state_sha256"])
                and digest(seed.get("parent_receipt_sha256"))
                and all(restore[k] == seed[k] for k in ("state_sha256", "bookmark_sha256", "rom_sha256"))
                and restore["after"] == target["initial"], "restore does not match earned checkpoint")
        ops = ops[1:]
    else:
        require(digest(seed["sram_sha256"]) and not seed.get("state_sha256"), "missing exact battery origin")
        require(type(seed["file"]) is int and seed["file"] in (1, 2, 3) and seed["file"] == route["selected_file"],
                "selected save slot does not match earned battery ancestry")
    previous = target["initial"]
    allowed = {"hold", "tap", "wait_until", "snapshot", "walk_dungeon_entrance", "check_dungeon_camera",
               "check_chute", "check_water", "check_wram", "check_minecart"}
    for op in ops:
        require(op["kind"] in allowed, "route contains an assisted or unknown operation")
        before, after = op["before"], op["after"]
        require(before == previous and after["frame"] - before["frame"] == op["frames"]
                and type(op["frames"]) is int and op["frames"] >= 0, "discontinuous replay observations")
        previous = after
    require(ops and previous == target["final"], "missing final route observation")
    return ops


def pressed(op, button):
    return (op["kind"] in ("tap", "hold", "walk_dungeon_entrance") and op["frames"] > 0
            and button in op.get("button", "").split(","))


def indoors(state, room):
    return state["room_id"] == room and state["module"] == 7 and state["indoors"] == 1


def first_kit(d4):
    return (d4["flippers"], d4["glove"], d4["hookshot"]) == (1, 0, 0)


def rescue(spec, ops):
    # A natural checkpoint in the Warden room cannot establish the approach.
    entered = fought = healed = False
    for op in ops:
        before, after = op["before"], op["after"]
        for state in (before, after):
            d4 = state["d4"]
            if (indoors(state, 0x28) and state["submodule"] == 0 and first_kit(d4)
                    and d4["small_keys"] == spec["start_small_keys"]
                    and d4["mask_owned"] == spec["start_mask_owned"] and d4["protector"] == 0):
                entered = True
            if not entered:
                continue
            if not fought:
                require(d4["small_keys"] == spec["start_small_keys"] and d4["mask_owned"] == 0,
                        "a first-visit approach sample carried a key or the Mask")
                fought = (indoors(state, spec["room"]) and state["submodule"] == 0
                          and state["room_flags"] & 0x80 == 0 and d4["warden_present"] is True
                          and d4["protector"] == 0)
            if not fought:
                continue
            if not indoors(state, spec["room"]):
                entered = fought = healed = False
                continue
            if (state["room_flags"] & 0x80 and d4["warden_present"] is False
                    and d4["protector_healing"] is True and d4["protector"] == 0 and d4["mask_owned"] == 0):
                healed = True
            if healed and d4["protector"] == 1 and d4["mask_owned"] == spec["mask_owned"]:
                return verdict("passed", "Zero keys at entrance, approach samples and $46 arrival. Warden defeat, Protector Healing and Mask reward observed.")
    raise Unverified("no observed zero-key arrival and Protector Mask reward in $46")


def correct_kit(state, spec):
    d4 = state["d4"]
    if spec["room"] == 0x46:
        return (d4["mask_owned"] == spec["mask_owned"] and d4["protector"] == spec["protector"]
                and state["room_flags"] & 0x80 != 0 and d4["warden_present"] is False)
    if d4["mask_owned"] != spec["mask_owned"] or d4["diving"] != spec["diving"]:
        return False
    if spec["mask_owned"]:
        return d4["current_form"] == 2 and d4["protector"] == 1
    return first_kit(d4) and d4["current_form"] == 0 and d4["protector"] == 0


def near_pot(state, spec, *, facing=False):
    x, y = spec["pot_tile"]
    dx, dy = state["lx"] - 8*x, state["ly"] - 8*y
    if not facing:
        return abs(dx) <= 20 and -28 <= dy <= 18
    direction = state["facing"]
    return ((direction == 2 and abs(dx) <= 9 and -26 <= dy <= 3)
            or (direction == 0 and abs(dx) <= 9 and 0 <= dy <= 16)
            or (direction == 4 and 0 <= dx <= 16 and abs(dy) <= 12)
            or (direction == 6 and -20 <= dx <= 0 and abs(dy) <= 12))


def pot_check(check_id, spec, ops):
    w0 = dived = False
    conforming = None
    unattributed_change = False
    for index, op in enumerate(ops):
        before, after = op["before"], op["after"]
        if not indoors(before, spec["room"]):
            w0 = (check_id == "pre_mask_w0" and indoors(before, spec["from_room"])
                  and indoors(after, spec["room"]) and pressed(op, "Right")
                  and 0 <= after["lx"] <= 48 and abs(after["ly"]-spec["entry_local_y"]) <= spec["entry_y_tolerance"])
            dived = False
        if (indoors(before, spec["room"]) and indoors(after, spec["room"]) and pressed(op, "Y")
                and before["d4"]["diving"] == 0 and before["d4"]["mask_owned"] == 1
                and after["d4"]["diving"] == 1):
            dived = True
        if not (pressed(op, "A") and indoors(before, spec["room"]) and before["submodule"] == 0
                and correct_kit(before, spec) and near_pot(before, spec, facing=True)):
            continue
        if check_id == "pre_mask_w0" and not w0:
            continue
        if check_id == "earned_mask_dive" and not dived:
            continue
        if check_id == "pre_mask_surface" and (before["link_state"], before["layer"]) != (4, 1):
            continue
        start = before["d4"]
        if check_id == "post_warden_pot" and (start["small_keys"] != spec["start_small_keys"]
                or start.get("pot_tile") != spec["pot_tile"] or before["layer"] != 0):
            continue
        if not (0x70 <= start["pot_attr"] <= 0x7F and start["carrying"] == 0 and start["key_at_pot"] is False
                and before["room_flags"] & 0x60 == 0):
            continue
        # A lifts, the dropped E4 appears, then Link steps onto it. Attribute
        # changes and an actual sprite distinguish this pot from unrelated keys.
        lifted = False
        for following in ops[index:]:
            end = following["after"]
            if not (indoors(end, spec["room"]) and near_pot(end, spec) and correct_kit(end, spec)):
                break
            d4 = end["d4"]
            delta = d4["small_keys"] - start["small_keys"]
            lifted |= (d4["carrying"] != 0 and d4["pot_attr"] != start["pot_attr"] and d4["key_at_pot"] is True)
            if delta == 1 and lifted and d4["key_at_pot"] is False:
                if delta != spec["small_keys_delta"]:
                    return verdict("failed", f"Observed the pot drop a Small Key and Link collect it (key delta {delta:+}).")
                if check_id == "post_warden_pot":
                    conforming = verdict("passed", "After the rescue Link lifted the $46 pot at (45,54) and collected its key (0 to 1).")
                else:
                    conforming = verdict("passed", "Earned Zora form dived, lifted the pot and collected its Small Key (+1).")
                break
            if delta:
                unattributed_change = True
                break
            if (spec["small_keys_delta"] == 0 and not lifted and d4["pot_attr"] == start["pot_attr"]
                    and d4["key_at_pot"] is False and d4["carrying"] == 0
                    and end["frame"] - before["frame"] >= 24):
                conforming = verdict("passed", "At the tested contact A left the pot intact and the key count unchanged.")
    require(not unattributed_change, "unattributed key change at the tested pot")
    if conforming:
        return conforming
    raise Unverified(f"missing qualified approach, lift attempt, or settled outcome for the ${spec['room']:02X} pot")


def evaluate(check_id: str, rom_sha256: str, receipt: dict) -> dict:
    try:
        checks = load_d4_intent()["checks"]
        require(check_id in checks and digest(rom_sha256), "unknown check or incomplete cartridge SHA-256")
        require(isinstance(receipt, dict), "no native receipt")
        if receipt.get("schema") != "oos.paired_replay.v1":
            legacy = controls(check_id, checks[check_id], rom_sha256, receipt)
            require(legacy is not None, "unrecognized or altered native receipt")
            return legacy
        require(receipt.get("mode") == "dungeon", "expected dungeon replay")
        targets = [t for t in receipt["targets"] if t["rom_sha256"] == rom_sha256]
        require(len(targets) == 1, "need one target matching the exact cartridge SHA-256")
        ops = earned_operations(targets[0], rom_sha256)
        spec = checks[check_id]
        if check_id == "zero_key_rescue":
            return rescue(spec, ops)
        pot_field = "d4_warden_pot_item" if check_id == "post_warden_pot" else "d4_pot_item"
        require(targets[0][pot_field] == spec["pot_item"], "upper pot item on this cartridge is unverified")
        result = pot_check(check_id, spec, ops)
        if check_id == "pre_mask_w0" and rom_sha256 in DRY_CONTROLS.values() and result["status"] == "passed":
            return verdict("failed", "Another corroborated W0 approach on these same bytes collected the dry key.")
        return result
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        return verdict("unverified", str(exc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=load_d4_intent()["checks"])
    parser.add_argument("--rom-sha256", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    try:
        receipt = json.loads(args.receipt.read_text())
    except (OSError, ValueError) as exc:
        result = verdict("unverified", str(exc))
    else:
        result = evaluate(args.check, args.rom_sha256, receipt)
    print(json.dumps(result, indent=2))
    return {"passed": 0, "failed": 1, "unverified": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
