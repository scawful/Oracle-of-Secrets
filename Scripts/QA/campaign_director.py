"""Run a campaign objective through controller inputs, preserving both modes' knowledge boundaries."""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path

import campaign_encounter as encounter
import campaign_soaring
import campaign_woods
from campaign_atlas import CampaignAtlas
from campaign_motor import cell_key, choose_action as move_toward, settled, snapshot, validate_goal
from campaign_progression import CREDITS_END, ITEMS, suggest, progression_graph
from campaign_screen import visible_controls
from campaign_model import CampaignModelError, INPUT_BUTTONS
from campaign_harbor import harbor_passage
from campaign_intro import DOCKS, DOCKS_ROUTE_ROMS, HARBOR_R7_ROMS, UPPER_CABIN, WEST_ROOM, east_rail, village_passage
from campaign_maku import BRIEFING_SETTLE_FRAMES, maku_briefing
from campaign_origins import (
    GIRL_MAKU_PEARL_ROMS, forest_sword_minish, girl_maku_pearl, maku_return_home, origins_approach, origins_exit, origins_forest, origins_forest_owl,
    origins_pearl, origins_sword_return,
)

DIRECTIONS = ("up", "down", "left", "right")
BUTTONS = (*DIRECTIONS, "a", "b", "x", "y", "l", "r", "start", "select", "neutral")
HOUSE = {"indoors": 1, "room": 0x104}
HOUSE_DOOR = {"kind": "transition", "x": 2424, "y": 8648, "tolerance": 7,
              "scope": HOUSE, "direction": "down", "destination": {"indoors": 0, "area": 0x33}}
# Cliff road approach used by Tests/native/intro_smoke.json; a goal still requires normal travel.
VILLAGE_CLIFF = {"kind": "transition", "x": 0x970, "y": 0xAD0, "tolerance": 5,
                 "direction": "down", "scope": {"indoors": 0},
                 "destination": {"indoors": 1, "room": 0xFE}}
# Room $FE (hole $80 landing): east chamber -> north stair -> upper hall ->
# west stair -> west of the bench, read from the room's collision map.
CAVE_FE_WAYPOINTS = ((7572, 8016), (7568, 7892), (7408, 7896), (7408, 8008), (7392, 8008), (7392, 8080))
FLOOR_MODULES = (0x07, 0x09, 0x0B)
PROFILES = ("average", "careful", "sloppy")
AFTER_ABYSS = ("origins-exit", "forest-of-dreams", "forest-owl", "kalyxo-return", "maku-briefing")


def timing(pick, profile, memory, capacity):
    hold, release = pick["hold_frames"], pick["release_frames"]
    if (pick["action"] in DIRECTIONS and pick["skill"] in ("walk", "visual navigation")
            and pick.get("evidence", {}).get("reason") != "push_transition"):
        index = memory["directional_decisions"] = memory.get("directional_decisions", 0) + 1
        if profile == "careful":
            hold, release = min(hold, 6), release + 4
        elif profile == "sloppy":
            hold, release = hold + (3 if index % 6 == 0 else 0), release + 10
    hold = min(hold, capacity)
    return {"button": pick["action"], "hold_frames": hold, "release_frames": min(release, capacity - hold)}


def add_options(parser: argparse.ArgumentParser, *, series=False) -> None:
    choices = ("model", "first-time", "informed") if series else ("scripted", "model", "first-time", "informed")
    parser.add_argument("--mode", choices=choices, default="model" if series else "scripted")
    parser.add_argument("--objective", default="", help="Player's task in plain language")
    parser.add_argument("--until", help="credits, impa, village-hole, village-exit, docks-exit, boat-landing, farore, abyss, " + ", ".join(AFTER_ABYSS) + ", woods:north/first-west/south/exit, stop:D1–D8/S0–S3/FORTRESS, room:N, area:N, message:N, crystal:MASK, or item:NAME")
    parser.add_argument("--route", type=Path, help="Informed waypoint, transition and interaction sequence (JSON)")
    parser.add_argument("--profile", choices=tuple(PROFILES), default="average")


def options(args):
    until = args.until or "credits"
    parse_target(until)
    route = []
    if args.route:
        if args.mode != "informed":
            raise ValueError("--route requires informed mode")
        with args.route.open("rb") as handle:
            raw = handle.read(64 * 1024 + 1)
        if len(raw) > 64 * 1024:
            raise ValueError("Campaign route exceeds 64 KiB")
        route = json.loads(raw)
        if not isinstance(route, list) or not 1 <= len(route) <= 128:
            raise ValueError("Expected between 1 and 128 route steps")
        for waypoint in route:
            if not isinstance(waypoint, dict):
                raise ValueError("Expected an object for each route step")
            if waypoint.get("kind") == "input":
                if waypoint.get("button") not in BUTTONS:
                    raise ValueError("Unknown route button")
                if type(waypoint.get("attempts", 8)) is not int or not 1 <= waypoint.get("attempts", 8) <= 100:
                    raise ValueError("Input attempt limit outside 1–100")
                parse_target(waypoint.get("until", ""))
            elif waypoint.get("kind") == "fly":
                campaign_soaring.validate_goal(waypoint)
            elif waypoint.get("kind") in ("equip", "interact", "combat"):
                encounter.validate_goal(waypoint)
            else:
                validate_goal(waypoint)
    if len(args.objective) > 600:
        raise ValueError("Use a player objective under 600 characters")
    return {"mode": args.mode, "objective": args.objective, "until": until,
            "finish_on_route": bool(route and not args.until),
            "profile": args.profile, "route": route}


def parse_target(text):
    if not isinstance(text, str):
        raise ValueError("Expected a campaign objective string")
    if text in ("impa", "village-hole", "village-exit", "docks-exit", "boat-landing", "farore",
                "abyss", *AFTER_ABYSS, "credits"):
        return text, None
    kind, sep, value = text.partition(":")
    if kind == "woods" and (value in campaign_woods.INTERMEDIATE_EXITS or value == "exit"):
        return kind, value
    if sep and kind in ("room", "area", "crystal", "message"):
        try:
            number = int(value, 0)
        except ValueError:
            raise ValueError(f"Invalid numeric objective {text!r}") from None
        maximum = {"room": 0x1FF, "area": 0xFF, "crystal": 0xFF, "message": 0xFFFF}[kind]
        if not 0 <= number <= maximum or (kind == "crystal" and not number):
            raise ValueError(f"Invalid {kind} value")
        return kind, number
    if sep and kind == "stop":
        from campaign_survey import STOPS
        if value.upper() in STOPS:
            return kind, value.upper()
    if sep and kind == "item" and value in ITEMS:
        return kind, value
    raise ValueError(f"Unknown campaign objective {text!r}")


def reached(target, capture, *, stop=None):
    kind, value = parse_target(target)
    state = capture["state"]
    observer = capture.get("observer", {})
    flags = observer.get("flags", {})
    floor = state["module"] in FLOOR_MODULES and state["sub"] == 0 and state["bright_q"] == 15
    if kind == "woods":
        return campaign_woods.reached(value, capture, {})
    if kind == "stop":
        return bool(stop and stop.get("fixture_room") == state["room"] and floor and state["module"] == 7
                    and state["indoors"] == 1 and flags.get("entrance") == stop.get("entrance"))
    if kind == "room":
        return floor and state["module"] == 7 and state["indoors"] == 1 and state["room"] == value
    if kind == "area":
        return floor and state["module"] != 7 and state["indoors"] == 0 and state["area"] == value
    if kind == "message":
        return bool(state["msg_sub"]) and state["message"] == value
    if kind == "credits":
        return state["module"] == 0x1A and state["sub"] == CREDITS_END
    if kind == "impa":
        return floor and flags.get("follower") == 1
    if kind == "village-hole":
        return reached("room:0xfe", capture) and bool(flags.get("part00", 0) & 2)
    if kind == "village-exit":
        return reached("area:0x23", capture) and bool(flags.get("part00", 0) & 2)
    if kind == "docks-exit":
        return (floor and state["module"] == 9 and not state["indoors"] and state["area"] == DOCKS
                and state["room"] == WEST_ROOM and flags.get("follower") == 1
                and bool(flags.get("part00", 0) & 2))
    if kind == "boat-landing":
        return (floor and state["module"] == 9 and not state["indoors"] and state["room"] == UPPER_CABIN
                and state["area"] == DOCKS and flags.get("follower") == 1
                and 744 <= state["x"] <= 808 and 3383 <= state["y"] <= 3412)
    if kind == "farore":
        return bool(state["msg_sub"]) and state["message"] == 0x0E and state["area"] == 0x2A
    if kind == "abyss":
        return (floor and state["module"] == 9 and not state["indoors"] and not state["msg_sub"]
                and 0x40 <= state["area"] < 0x80 and state["game_state"] >= 2
                and state["saved_world"] == 0x40 and flags.get("follower") == 0
                and bool(flags.get("story2", 0) & 4))
    if kind == "item":
        return floor and value in observer.get("inventory", {})
    if kind == "origins-exit":
        return (floor and state["module"] == 9 and not state["indoors"] and not state["msg_sub"]
                and state["area"] == 0x40 and state["room"] == 0x005
                and flags.get("entrance") == 0x76 and "moon_pearl" in observer.get("inventory", {})
                and abs(state["x"] - 200) <= 8 and abs(state["y"] - 235) <= 8)
    if kind == "forest-of-dreams":
        return (floor and state["module"] == 9 and not state["indoors"] and not state["msg_sub"]
                and state["area"] == 0x58 and state["saved_world"] == 0x40
                and "moon_pearl" in observer.get("inventory", {}))
    if kind == "forest-owl":
        return (floor and state["module"] == 9 and not state["indoors"] and not state["msg_sub"]
                and state["area"] == 0x50 and state["saved_world"] == 0x40
                and flags.get("eon_owl", 0) & 2 != 0 and "moon_pearl" in observer.get("inventory", {}))
    if kind == "kalyxo-return":
        return (floor and state["module"] == 9 and not state["indoors"] and not state["msg_sub"]
                and state["area"] == 0x2A and state["saved_world"] == 0
                and flags.get("eon_owl", 0) & 2 != 0
                and {"moon_pearl", "sword", "shield"} <= observer.get("inventory", {}).keys()
                and abs(state["x"] - 1328) <= 8 and abs(state["y"] - 2755) <= 8)
    if kind == "maku-briefing":
        return (floor and state["module"] == 9 and not state["indoors"] and not state["msg_sub"]
                and state["area"] == 0x80 and state["saved_world"] == 0 and state["game_state"] == 2
                and bool(flags.get("maku_tree", 0) & 1) and bool(flags.get("story", 0) & 2)
                and flags.get("map_icon") == 1)
    return floor and state.get("crystals", 0) & value == value


def control(button, skill, cue, expectation, hold=4, release=8, evidence=None):
    return {"action": button, "skill": skill, "cue": cue, "expectation": expectation,
            "hold_frames": hold, "release_frames": release, "evidence": evidence or {}}


def policy_key(config):
    # Managed model identifiers are per invocation. Its last visible goal and
    # the motor's learned edges remain portable when that instance is unloaded.
    policy = {k: v for k, v in config.items() if k != "until"}
    return hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest()


class CampaignDirector:
    def __init__(self, config, memory, *, endpoint="", model="", rom=None, lakesnes_dir=None):
        self.config = config
        self.memory = memory
        self.endpoint = endpoint
        self.model = model
        self.rom = rom
        self.lakesnes_dir = lakesnes_dir
        self._atlas = None
        self._seams = {}
        self._stops = {}

    @property
    def atlas(self):
        if self._atlas is None and self.rom is not None:
            self._atlas = CampaignAtlas(self.rom)
        return self._atlas

    def motor(self, runtime, goal, label, capacity):
        memory = self.memory.setdefault("motor", {})
        result = move_toward(runtime, goal, memory, remaining_frames=capacity)
        if result["status"] != "running":
            return result
        return control(result["action"], "walk", label, "Approach the target and check the resulting position.",
                       result["hold_frames"], result["release_frames"], result["evidence"])

    def walk(self, runtime, state, goal, label, capacity):
        # Keep an earned route across episodes. A new destination or observed area
        # invalidates the intermediate points, including after an early transition.
        if state["indoors"] or not self.atlas:
            return self.motor(runtime, goal, label, capacity)
        key = [state["area"], goal["kind"], goal["x"], goal["y"], goal.get("direction"),
               state.get("current_form", 0)]
        plan = self.memory.get("walk_plan", {})
        if plan.get("key") != key:
            plan = self.memory["walk_plan"] = {"key": key, "blocked": [], "index": 0}
        while True:
            if "points" not in plan:
                points = self.atlas.waypoints(state, goal, blocked=plan["blocked"])
                plan["points"] = [[g["x"], g["y"]] for g in points or []]
                plan["index"] = 0
            intermediate = plan["index"] < len(plan["points"])
            if intermediate:
                x, y = plan["points"][plan["index"]]
                current = {"kind": "waypoint", "x": x, "y": y, "tolerance": 3,
                           "scope": {"indoors": 0, "area": state["area"]}}
            else:
                current = goal
            pick = self.motor(runtime, current, label, capacity)
            if pick.get("status") == "reached" and intermediate:
                plan["index"] += 1
                continue
            if (pick.get("status") == "blocked" and intermediate
                    and len(plan["blocked"]) < 3):
                mx, my = current["x"] - state["x"], current["y"] - state["y"]
                direction = ("right" if mx > 0 else "left") if abs(mx) > abs(my) else ("down" if my > 0 else "up")
                plan["blocked"].append([state["x"], state["y"], direction])
                del plan["points"]
                self.memory.pop("motor", None)
                continue
            return pick

    def try_recovery(self, runtime, state, goal, objective, capacity, timeout):
        """Sample a bounded lateral escape with real inputs in the live room."""
        observed = snapshot(runtime)
        if not settled(observed) or capacity < 2 or timeout <= 0:
            return None
        key = [observed["indoors"], observed["room"] if observed["indoors"] else observed["area"],
               goal["x"], goal["y"]]
        recovery = self.memory.get("live_detour", {})
        if recovery.get("goal") != key:
            recovery = self.memory["live_detour"] = {"goal": key, "attempts": 0, "tried": {}}
        if recovery["attempts"] >= 8:
            return None
        x, y = observed["x"], observed["y"]
        cell = cell_key(observed, x, y)
        tried = recovery["tried"].setdefault(cell, [])
        motor = self.memory.setdefault("motor", {})
        blocked = motor.get("edges", {}).get(cell, {})
        dx, dy = goal["x"] - x, goal["y"] - y
        if abs(dx) >= abs(dy):
            preferred = ["down", "up"] if dy >= 0 else ["up", "down"]
            preferred.append("left" if dx > 0 else "right")
        else:
            preferred = ["right", "left"] if dx >= 0 else ["left", "right"]
            preferred.append("up" if dy > 0 else "down")
        action = next((item for item in preferred if item not in tried and not blocked.get(item)), None)
        if action is None:
            return None
        tried.append(action)
        recovery["attempts"] += 1
        hold = min(8, capacity - 1)
        motor.update(attempts=0, pushing_transition=False, transition_stalls=0,
                     pending={"before": observed, "action": action, "hold_frames": hold,
                              "purpose": "live_collision_detour"})
        self.memory.pop("walk_plan", None)
        return control(action, "live collision detour", objective,
                       "Check the next live position before choosing another direction.",
                       hold, 1, {"origin": [x, y], "blocked_directions": list(blocked),
                                 "attempt": recovery["attempts"]})

    def encounter(self, runtime, goal, label, capacity):
        result = encounter.choose_action(runtime, goal, self.memory.setdefault("encounter", {}),
                                         remaining_frames=capacity)
        if result["status"] != "running":
            return result
        return control(result["action"], goal["kind"], label, result["evidence"]["reason"],
                       result["hold_frames"], result["release_frames"], result["evidence"])

    def stop_record(self, stop):
        if stop not in self._stops and self.atlas:
            from campaign_survey import CHECKPOINTS, resolve_stop
            self._stops[stop] = resolve_stop(stop, progression_graph(), json.loads(CHECKPOINTS.read_bytes()),
                                             self.atlas.context.read_entrances())
        return self._stops.get(stop, {})

    def target_reached(self, target, capture):
        kind, value = parse_target(target)
        if kind == "woods":
            return campaign_woods.reached(value, capture, self.memory)
        if kind == "maku-briefing":
            if not reached(target, capture):
                self.memory.pop("maku_settled_at", None)
                return False
            briefing = self.memory.get("maku_briefing", {})
            if "stage" in briefing:
                return bool(briefing.get("complete"))
            # A screen-only player (or a fresh planner) has no route cursor.
            # The observer waits through the same post-dialogue reward window.
            frame = capture["timeline_frame"]
            return frame - self.memory.setdefault("maku_settled_at", frame) >= BRIEFING_SETTLE_FRAMES
        if kind == "boat-landing":
            state = capture["state"]
            flags = capture.get("observer", {}).get("flags", {})
            witness = self.memory.setdefault("rail_witness", {})
            on_ship = (state["module"] == 9 and state["area"] == DOCKS and not state["indoors"]
                       and state["room"] == UPPER_CABIN and flags.get("follower") == 1)
            if not on_ship:
                witness.clear()
            elif 688 <= state["x"] <= 736 and 3363 <= state["y"] <= 3378:
                witness["deck"] = True
            if on_ship and witness.get("deck") and flags.get("link_state") == 0x0C:
                if 722 <= state["x"] <= 788 and 3370 <= state["y"] <= 3412:
                    witness["airborne"] = True
            landed = witness.get("airborne") and flags.get("link_state") == 0
            if not (landed or self.memory.get("east_rail", {}).get("complete")):
                return False
        return reached(target, capture, stop=self.stop_record(value) if kind == "stop" else None)

    def next_area(self, state, destination):
        atlas = self.atlas
        if not atlas or state["indoors"] or not 0 <= state["area"] < 0x80:
            return None
        world = state["area"] & 0x40
        if not world <= destination < world + 64:
            return None
        parent = lambda screen: atlas.context.parent_and_size(screen)[0]
        start, target = parent(state["area"]), parent(destination)
        if start == target:
            return None
        neighbors = {}
        allowed = set(range(world, world + 64))
        if world == 0 and state["game_state"] == 0:
            intro = next(stage for stage in progression_graph()["stages"] if stage["id"] == "Part0_Intro")
            allowed &= {int(area, 16) for area in intro["unlocked_areas"]}
        for cell in sorted(allowed):
            x, y = cell % 8, (cell % 64) // 8
            for nx, ny in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)):
                adjacent = world + ny * 8 + nx
                if 0 <= nx < 8 and 0 <= ny < 8 and adjacent in allowed:
                    a, b = parent(cell), parent(adjacent)
                    if a != b:
                        neighbors.setdefault(a, set()).add(b)
        # A rejected seam is local to this story/inventory state. Another path
        # remains eligible even when its first step leads away from the target.
        guards = self.memory.setdefault("rejected_seams", [])
        context = [state["game_state"], state.get("crystals", 0)]
        rejected = {(a,b) for a,b,c in guards if c == context}
        for _ in range(len(neighbors.get(start, ()))):
            queue = deque([(start, [])])
            seen = {start}
            path = []
            while queue:
                current, so_far = queue.popleft()
                if current == target:
                    path = so_far
                    break
                for other in sorted(neighbors.get(current, ())):
                    if other not in seen and (current, other) not in rejected:
                        seen.add(other)
                        queue.append((other, [*so_far, other]))
            if not path:
                return None
            hop = path[0]
            key = start, hop, state["game_state"], state.get("crystals", 0)
            goal = self._seams.get(key)
            if goal is None:
                avoid = [entry[2:4] for entry in self.memory.get("seam_lanes", [])
                         if entry[:2] == [start, hop] and entry[4] == context]
                goal = atlas.seam_goal(state, hop, avoid=avoid)
            if goal:
                self._seams[key] = goal
                self.memory["last_seam"] = [start, hop, goal["x"], goal["y"], context]
                return goal
            rejected.add((start, hop))
            guards.append([start, hop, context])
        return None

    def explore_dungeon(self, runtime, state):
        room, entrance = state["room"], runtime.u8(0x7E010E)
        memory = self.memory.setdefault("dungeon_exploration", {})
        visit = memory.setdefault(str(entrance), {"rooms": [], "blocked_doors": [], "chests": []})
        if room not in visit["rooms"]:
            visit["rooms"].append(room)
        if not self.atlas:
            return None
        probe = dict(state, link_layer=runtime.u8(0x7E00EE), keys=runtime.u8(0x7EF36F))
        # Select a door to a room that has never been observed in this dungeon.
        # Strong matched doors may direct the first step through a visited room.
        candidates = self.atlas.dungeon_rooms(entrance)
        candidates.sort(key=lambda other: (abs(room % 16 - other % 16) + abs(room // 16 - other // 16), other))
        for other in candidates:
            if other not in visit["rooms"]:
                goal = self.atlas.dungeon_goal(probe, other, entrance_id=entrance,
                                              blocked=[tuple(e) for e in visit["blocked_doors"]])
                if goal:
                    return goal
        return None

    def destination(self, runtime, state, kind, target):
        atlas = self.atlas
        if atlas is None:
            return None
        if state["indoors"]:
            if kind == "room" and state["room"] != target:
                probe = dict(state, link_layer=runtime.u8(0x7E00EE))
                goal = atlas.dungeon_goal(probe, target, entrance_id=runtime.u8(0x7E010E),
                                          keys=runtime.u8(0x7EF36F))
                if goal:
                    return goal
                if target in atlas.dungeon_rooms(runtime.u8(0x7E010E)) or not any(
                        entrance["room"] == target for entrance in atlas.entrances()):
                    return None
            return atlas.underworld_exit_goal(state)
        # Grove and Tree House share $80. Only the western grove entered
        # through fake room $180 (or $150, Girl Maku's return) has the south passage back to Kalyxo.
        if (runtime.rom_sha256 in HARBOR_R7_ROMS and state["area"] == 0x80
                and state["room"] in (0x180, 0x150) and state["x"] < 256 and state["saved_world"] == 0
                and ((kind == "area" and target < 0x40) or
                     (kind == "room" and not any(e["room"] == target for e in atlas.available_entrances(state))
                      and any(e["room"] == target and e["area"] < 0x40 for e in atlas.entrances())))):
            return {"kind": "transition", "x": 128, "y": 478, "tolerance": 5, "direction": "down",
                    "scope": {"indoors": 0, "area": 0x80, "room": state["room"]},
                    "destination": {"indoors": 0, "area": 0x2A}}
        if kind == "area":
            return self.next_area(state, target)
        entries = [e for e in atlas.world_entrances(state) if e["room"] == target]
        entries.sort(key=lambda e: abs(e["x"] - state["x"]) + abs(e["y"] - state["y"]))
        for row in entries:
            goal = (atlas.entrance_goal(row["entrance_id"], state) if row["area"] == state["area"]
                    else self.next_area(state, row["area"]))
            if goal:
                return goal
        return None

    def vision(self, png, history, timeout, objective):
        from campaign_vision import navigate
        # This watchdog uses only pixels. A repeated animated scene can still
        # need exploration; literal repeated identical pictures have a bound.
        signature = hashlib.sha256(png).hexdigest()
        prior = self.memory.get("still_picture", {})
        count = prior.get("count", 0) + 1 if prior.get("sha256") == signature else 1
        self.memory["still_picture"] = {"sha256": signature, "count": count}
        if count > 32:
            return {"status": "blocked", "reason": "33 consecutive identical player-visible pictures"}
        menu = visible_controls(png)
        if menu and len(menu[1]) == 1:
            cue, (command,) = menu
            self.memory.pop("visual", None)
            if command == "neutral":
                return control("neutral", "wait for picture", cue, "A picture appears.", 30, 0)
            return control(INPUT_BUTTONS[command], "file menu", cue, "Advance the visible file menu.", 3, 12)
        notes = self.memory.setdefault("visible_landmarks", [])
        last = self.memory.get("visual", {})
        try:
            decision, memory = navigate(png, history, last, endpoint=self.endpoint, model=self.model,
                                        timeout=timeout, objective=objective, landmarks=notes)
        except CampaignModelError as error:
            attempts = self.memory.get("visual_errors", 0) + 1
            self.memory["visual_errors"] = attempts
            if attempts >= 3:
                return {"status": "blocked", "reason": f"Three local perception failures: {error}"}
            self.memory.pop("visual", None)
            return control("neutral", "reobserve picture", str(error)[:180], "Read a fresh picture.", 6, 0)
        self.memory.pop("visual_errors", None)
        if memory.get("feedback") == "new_goal" and last.get("goal", {}).get("kind") in ("door", "walk", "talk", "tool"):
            label = last["goal"]["label"]
            note = {"landmark": label, "last_input": last.get("last_action"),
                    "observation": last.get("feedback", "unknown")}
            if not notes or notes[-1] != note:
                notes.append(note)
                del notes[:-12]
        self.memory["visual"] = memory
        action = decision["action"]
        return {**decision, "skill": "visual navigation",
                "hold_frames": 12 if action in DIRECTIONS else 4, "release_frames": 8}

    def milestone(self, capture):
        flight_pending = (self.memory.get("route_index", 0) < len(self.config["route"])
                          and self.config["route"][self.memory.get("route_index", 0)]["kind"] == "fly")
        if not flight_pending and self.target_reached(self.config["until"], capture):
            return {"status": "reached", "reason": self.config["until"]}
        if self.config.get("finish_on_route") and self.memory.get("route_index", 0) >= len(self.config["route"]):
            return {"status": "reached", "reason": "route_complete"}
        return None

    def route_action(self, runtime, capture, capacity):
        route = self.config["route"]
        index = self.memory.get("route_index", 0)
        while index < len(route):
            goal = route[index]
            label = goal.get("name", f"Route step {index + 1}")
            if goal["kind"] == "input":
                if not self.target_reached(goal["until"], capture):
                    used = self.memory.get("input_attempts", 0)
                    if used >= goal.get("attempts", 8):
                        return {"status": "blocked", "reason": f"{label}: expected {goal['until']}"}
                    self.memory["input_attempts"] = used + 1
                    return control(goal["button"], "interaction", label, f"Observe {goal['until']}.")
            else:
                if goal["kind"] == "fly":
                    flight = self.memory.setdefault("flight", {})
                    pick = campaign_soaring.next_input(runtime, capture["state"], flight, capacity)
                    if pick.get("status") == "reached":
                        self.memory.pop("flight", None)
                elif goal["kind"] in ("equip", "interact", "combat"):
                    pick = self.encounter(runtime, goal, label, capacity)
                elif goal["kind"] == "transition" and all(capture["state"].get(k) == v
                                                          for k, v in goal["destination"].items()):
                    # Admit only a transition that was actually attempted from its origin.
                    if self.memory.get("route_departed") != index:
                        return {"status": "blocked", "reason": f"{label}: already in destination"}
                    pick = {"status": "reached"}
                else:
                    self.memory["route_departed"] = index
                    pick = self.walk(runtime, capture["state"], goal, label, capacity)
                if pick.get("status") != "reached":
                    return pick
            index += 1
            self.memory.update(route_index=index, input_attempts=0)
            self.memory.pop("motor", None)
            self.memory.pop("encounter", None)
            self.memory.pop("walk_plan", None)
        return {"status": "reached", "reason": "route_complete"}

    def note_dialogue(self, state, flags):
        # A single line can occupy many input frames. Count distinct openings.
        signature = [state["area"], state["room"] if state["indoors"] else -1,
                     state["message"], state["x"] // 64, state["y"] // 64,
                     state["game_state"], flags.get("follower"), flags.get("story2")]
        if self.memory.get("active_line") == signature:
            return
        self.memory["active_line"] = signature
        recent = self.memory.setdefault("dialogue_starts", [])
        recent.append(signature)
        del recent[:-32]
        seam = self.memory.get("last_seam")
        if (recent.count(signature) >= 2 and seam and not state["indoors"] and state["area"] == seam[0]
                and abs(state["x"] - seam[2]) + abs(state["y"] - seam[3]) <= 100):
            avoid = self.memory.setdefault("seam_lanes", [])
            if seam not in avoid:
                avoid.append(seam)
                del avoid[:-48]
                self._seams.clear()
                self.memory.pop("walk_plan", None)
                self.memory.pop("motor", None)
        if recent.count(signature) >= 4:
            self.memory["dialogue_cycle"] = signature

    def detour(self, runtime, state, png, history, capacity, timeout, reason):
        prior = self.memory.get("visual_detour")
        key = [state["indoors"], state["room"] if state["indoors"] else state["area"],
               state["game_state"], state["crystals"]]
        if prior and prior["scene"] != key:
            self.memory.pop("visual_detour", None)
            return None
        if not prior:
            goal = self.memory.get("active_goal")
            if goal and all(state[k] == v for k, v in goal.get("scope", {}).items()):
                searched = self.try_recovery(runtime, state, goal, "Find a controller path out of the stall.",
                                             capacity, timeout)
                if searched:
                    return searched
            attempts = self.memory.setdefault("detour_scenes", [])
            if not self.model or attempts.count(key) >= 2:
                return {"status": "blocked", "reason": reason}
            attempts.append(key)
            del attempts[:-18]
            prior = self.memory["visual_detour"] = {"scene": key, "remaining": 12, "reason": reason}
            self.memory.pop("visual", None)
            self.memory.pop("visual_errors", None)
            self.memory.pop("settled_visits", None)
            seam = self.memory.get("last_seam")
            if seam and seam[0] == state["area"]:
                lanes = self.memory.setdefault("seam_lanes", [])
                if seam not in lanes:
                    lanes.append(seam)
                    del lanes[:-48]
                self._seams.clear()
        if prior["remaining"] <= 0:
            self.memory.pop("visual_detour")
            self.memory.pop("motor", None)
            self.memory.pop("walk_plan", None)
            return None
        prior["remaining"] -= 1
        task = "Look for another visible passage. The previous approach repeatedly stopped."
        pick = self.vision(png, history, timeout, (self.config["objective"] + " " + task).strip())
        if "action" in pick:
            pick["skill"] = "explore alternate passage"
            pick["evidence"] = {"trigger": prior["reason"], "remaining": prior["remaining"]}
        return pick

    def abyss_opening(self, runtime, state, inventory, capacity):
        in_shrine = state["indoors"] and state["room"] == 0x005
        if in_shrine:
            # The chest receipt uses dialogue. Finish the route's own button
            # release and observe the item before giving the textbox to generic play.
            pick = origins_pearl(runtime, state, self.memory.setdefault("origins_pearl", {}), capacity)
            if pick:
                return pick
        maku = self.memory.get("maku_pearl", {})
        if runtime.rom_sha256 in GIRL_MAKU_PEARL_ROMS and not maku.get("complete") and (
                maku.get("stage") is not None
                or ("moon_pearl" not in inventory and not state["msg_sub"]
                    and ((state["module"] == 9 and state["area"] in (0x40, 0x62, 0x5A))
                         or (state["indoors"] and state["room"] == 0x14C)))):
            # Since 2026-11-29 the Pearl is in Girl Maku's $014C, not the $005 chest.
            pick = girl_maku_pearl(runtime, state, self.memory.setdefault("maku_pearl", {}), self.atlas, capacity)
            if pick or "moon_pearl" not in inventory:
                return pick
        if "moon_pearl" not in inventory:
            if (not state["msg_sub"] and state["module"] != 0x0E
                    and (self.memory.get("origins") or (state["module"] == 9 and state["area"] == 0x40))):
                return origins_approach(runtime, state, self.memory.setdefault("origins", {}), self.atlas, capacity)
            return None
        if in_shrine or self.memory.get("origins_exit"):
            pick = origins_exit(runtime, state, self.memory.setdefault("origins_exit", {}), capacity)
            if pick:
                return pick
        if self.memory.get("origins_forest") or (not state["indoors"] and state["area"] in (0x40, 0x51)):
            pick = origins_forest(runtime, state, self.memory.setdefault("origins_forest", {}), self.atlas, capacity)
            if pick:
                return pick
        if self.memory.get("forest_owl") or (not state["indoors"] and state["area"] == 0x58):
            pick = origins_forest_owl(runtime, state, self.memory.setdefault("forest_owl", {}), self.atlas, capacity)
            if pick:
                return pick
        if runtime.rom_sha256 in GIRL_MAKU_PEARL_ROMS:
            # Wave 4 forest: Minish stump and bridge to the sword, then Girl Maku sends Link home.
            if self.memory.get("forest_sword_minish") or (not state["indoors"] and state["area"] in (0x50, 0x58)):
                pick = forest_sword_minish(runtime, state, self.memory.setdefault("forest_sword_minish", {}),
                                           self.atlas, capacity)
                if pick:
                    return pick
            return maku_return_home(runtime, state, self.memory.setdefault("maku_return", {}), self.atlas, capacity)
        if self.memory.get("forest_sword") or (not state["indoors"] and state["area"] == 0x50):
            return origins_sword_return(runtime, state, self.memory.setdefault("forest_sword", {}), self.atlas, capacity)
        return None

    def informed(self, runtime, capture, png, history, capacity, timeout):
        state = capture["state"]
        flags = capture.get("observer", {}).get("flags", {})
        if "current_form" in flags:
            state = {**state, "current_form": flags["current_form"]}
            capture = {**capture, "state": state}
        module = state["module"]
        if module in (0x12, 0x1B):
            # The game loads a spawn after a death. Timed inputs and waypoints
            # earned before the death no longer describe the player's position.
            for key in ("docks_passage", "village_passage", "harbor", "east_rail",
                        "origins", "maku_pearl", "origins_pearl", "origins_exit", "origins_forest", "forest_owl", "forest_sword", "forest_sword_minish", "maku_return",
                        "maku_briefing", "maku_settled_at", "rail_witness", "recovery", "walk_plan",
                        "motor", "house_respawn", "lost_woods", "woods_approach", "woods_grotto", "woods_final_west"):
                self.memory.pop(key, None)
            if module == 0x12:
                return control("a", "continue", "Game Over is active.", "Return to play.", 4, 36)
            return control("a", "choose spawn", "Spawn selection is active.", "Load the selected starting point.", 4, 24)
        if module in (0, 0x14):
            return control("start", "start game", "Title or attract mode.", "Open Player Select.", 3, 35)
        if module in (1, 4):
            menu = visible_controls(png)
            if menu:
                command = menu[1][0]
                button = {"select_highlighted_file": "start", "finish_name": "start",
                          "enter_highlighted_letter": "a", "up": "up", "neutral": "neutral"}[command]
                return control(button, "file menu", menu[0], "Advance the selected file.", 3, 12)
            return control("neutral", "menu transition", "Menu is being drawn.", "The menu becomes visible.", 24, 0)
        if module == 0x1A:
            return control("neutral", "credits", "Staff roll is active.", "Observe the ending.", 240, 0)
        route = self.config["route"]
        index = self.memory.get("route_index", 0)
        if index < len(route) and route[index]["kind"] in ("equip", "interact", "combat", "fly"):
            # Inventory and dialogue occupy module $0E. Let the in-flight
            # interaction observe them before the general UI handler advances.
            if self.memory.get("encounter") and (module == 0x0E or module in FLOOR_MODULES):
                pick = self.route_action(runtime, capture, capacity)
                if pick.get("status") != "reached" or self.config.get("finish_on_route"):
                    return pick
        target = self.config["until"]
        requested_kind, requested_value = parse_target(target)
        boat_route = (not route and runtime.rom_sha256 in DOCKS_ROUTE_ROMS and requested_kind in (
            "credits", "boat-landing", "farore", "abyss", *AFTER_ABYSS,
            "stop", "crystal", "item"))
        west_route = (not route and runtime.rom_sha256 in DOCKS_ROUTE_ROMS
                      and (boat_route or target == "docks-exit"
                           or (requested_kind, requested_value) == ("room", WEST_ROOM)))
        passage_key = "docks_passage" if west_route else "village_passage"
        if (not route and capture.get("observer", {}).get("flags", {}).get("follower") == 1
                and (west_route or target in ("credits", "village-hole", "village-exit", "farore", "abyss", "room:0xfe")
                     or self.memory.get(passage_key, {}).get("drop_frames"))):
            passage = village_passage(runtime, remaining_frames=capacity, through_docks=west_route,
                                      memory=self.memory.setdefault(passage_key, {}))
            if passage:
                return passage
        if boat_route and capture.get("observer", {}).get("flags", {}).get("follower") == 1:
            passage = harbor_passage(runtime, state, self.memory.setdefault("harbor", {}), capacity)
            if passage:
                return passage
            rail = east_rail(runtime, state, self.memory.setdefault("east_rail", {}), capacity)
            if rail:
                return rail
        woods = not route and campaign_woods.first_visit(
            runtime.rom_sha256, state, flags, (requested_kind, requested_value))
        if woods and state["area"] == 0x29 and module == 9 and state["sub"]:
            return control("neutral", "watch Lost Woods crossing", "The forest is scrolling.",
                           "Read the counter and Link's arrival position.", 24, 0)
        follows_shrine = (not route and state["game_state"] == 2 and flags.get("eon_owl", 0) & 1
                          and (requested_kind in ("credits", *AFTER_ABYSS, "stop", "item", "crystal")
                               or (requested_kind == "area" and requested_value in (0x50, 0x58))))
        if follows_shrine:
            inventory = capture["observer"]["inventory"]
            passage = self.abyss_opening(runtime, state, inventory, capacity)
            if (not passage and not state["saved_world"] and not state["indoors"]
                    and state["area"] in (0x2A, 0x80) and {"moon_pearl", "sword", "shield"} <= inventory.keys()):
                briefing = self.memory.setdefault("maku_briefing", {})
                passage = maku_briefing(runtime, state, briefing, capacity)
                if target == "maku-briefing" and briefing.get("complete") and reached(target, capture):
                    return {"status": "reached", "reason": target}
            if passage:
                if "action" in passage:
                    self.memory.pop("visual_detour", None)
                    self.memory.pop("visual_errors", None)
                return passage
        if state["msg_sub"] or self.memory.get("house_respawn"):
            from campaign_respawn import house_respawn_exit, inactive_gameplay_text
            if not route:
                exit_house = house_respawn_exit(runtime, state, self.memory.setdefault("house_respawn", {}), capacity)
                if exit_house:
                    return exit_house
            if inactive_gameplay_text(runtime, state):
                # Ignore the stale UI marker for policy only. The receipt retains it.
                state = {**state, "msg_sub": 0}
                capture = {**capture, "state": state}
        if state["msg_sub"] or module == 0x0E and state["sub"] == 2:
            self.note_dialogue(state, capture.get("observer", {}).get("flags", {}))

            return control("a", "advance dialogue", f"Message 0x{state['message']:03X} is active.",
                           "Advance the message.", 3, 16)
        self.memory.pop("active_line", None)
        if boat_route and module == 0x15 and state["sub"] in (7, 8) and state["game_state"] == 2:
            return control("a", "advance story scene", "The story scene is waiting for input.",
                           "Advance the scene and observe the next screen.", 4, 24)
        if module not in FLOOR_MODULES or state["sub"] or state["bright_q"] != 15:
            return control("neutral", "wait for game", f"Module 0x{module:02X}, submodule 0x{state['sub']:02X}.",
                           "Reach a stable game screen.", 36, 0)
        if (not route and state["area"] in (0x2A, 0x80) and state["game_state"] <= 2
                and runtime.u8(0x7EF303)):
            return control("neutral", "observe Farore", "The story sequence has control of Link.",
                           "Wait for the next line or the return of player control.", 32, 0)
        if (boat_route and state["area"] == 0x80 and state["game_state"] == 2
                and state["message"] == 0x21 and not capture["observer"]["flags"].get("story2", 0) & 4):
            return control("neutral", "observe Kydrog", "Kydrog has finished speaking in the glade.",
                           "Watch his ambush and the transition to the Abyss.", 32, 0)
        if self.memory.get("route_index", 0) < len(route):
            pick = self.route_action(runtime, capture, capacity)
            if pick.get("status") != "reached" or self.config.get("finish_on_route"):
                return pick

        if woods:
            if requested_kind in ("credits", "stop", "room") and state["area"] in (0x28, 0x18, 0x10):
                from campaign_woods_grotto import approach
                passage = approach(runtime, state, self.memory)
                if passage:
                    if "blocked" in passage:
                        return {"status": "blocked", "reason": passage["blocked"]}
                    if "control" in passage:
                        return passage["control"]
                    goal = passage["goal"]
                    pick = self.walk(runtime, state, goal, goal["name"], capacity)
                    if pick.get("status") == "reached":
                        return {"status": "blocked", "reason": "grotto_contact_reached_without_expected_change"}
                    return pick
            guards = [(s["x"], s["y"]) for s in runtime.list_active_sprites()
                      if s["type"] == campaign_woods.GUARD_TYPE] if state["area"] == 0x29 else []
            pick = campaign_woods.navigate(
                state, flags, self.memory,
                lambda goal, label: self.walk(runtime, state, goal, label, capacity), capacity,
                guards)
            if pick:
                return pick

        # Repeated exact settled scenes can also form a cycle (e.g. exiting a
        # house and immediately re-entering). Keep only a recent bounded window.
        flags = capture["observer"]["flags"]
        pose = [state["module"], state["area"], state["room"] if state["indoors"] else 0,
                state["x"] // 4, state["y"] // 4, state["game_state"], state["crystals"],
                flags.get("follower"), flags.get("part00"), flags.get("intro_state")]
        recent = self.memory.setdefault("settled_visits", [])
        recent.append(pose)
        del recent[:-64]
        cycle = self.memory.pop("dialogue_cycle", None)
        if cycle or recent.count(pose) >= 12 or self.memory.get("visual_detour"):
            reason = (f"Repeated conversation 0x{cycle[2]:03X} four times near the same position"
                      if cycle else "12 returns to the same settled pose and story state in the last 64 decisions")
            alternate = self.detour(runtime, state, png, history, capacity, timeout, reason)
            if alternate:
                return alternate
        frontier = suggest(capture)
        candidates = frontier["objectives"]
        objective = self.config["objective"] or next((g["title"] for g in candidates), "Explore the area")
        target_kind, target = requested_kind, requested_value
        goal = None
        flags = capture["observer"]["flags"]
        room, area = state["room"], state["area"]
        if state["game_state"] == 0 and state["indoors"] and room == 0x104:
            self.memory.pop("beach_cleared", None)
            if flags.get("intro_state", 0) < 2:
                return control("neutral", "wake up", "The bedroom sequence is still active.", "Regain control.", 24, 0)
            goal, objective = HOUSE_DOOR, "Walk through the south door of the house."
        elif target_kind in ("room", "area") and not (
                target_kind == "room" and state["game_state"] == 0 and (target == 0xFE or west_route)):
            goal = self.destination(runtime, state, target_kind, target)
            objective = f"Reach {target_kind} 0x{target:02X}."
        elif state["game_state"] == 0 and not state["indoors"] and area in (0x33, 0x3B) and not flags.get("follower"):
            if not self.memory.get("beach_cleared"):
                # A tile can be walkable and still lead straight back indoors.
                # Walk down the porch steps before planning around the house.
                if abs(state["x"] - 1976) <= 16 and 3440 <= state["y"] < 3601:
                    clearance = {"kind": "waypoint", "x": 1976, "y": 3605, "tolerance": 4,
                                 "scope": {"indoors": 0, "area": area}}
                    pick = self.motor(runtime, clearance, "Walk down the front steps onto open sand.", capacity)
                    if "skill" in pick:
                        return pick
                self.memory["beach_cleared"] = True
            # Published placements use different cells of the live sprite
            # staging table. Newer hooks suppress the older cells. Spot A
            # (Part00_StageBeachImpa, tile 27,42 of $33) is the current one.
            if runtime.u8(0x7FDF80 + 0x9AB) == 0x77:
                x, y = 1968, 3744
                approach = (x + 8, y - 24)
            elif runtime.u8(0x7FE8BB) == 0x77:
                x, y = 1968, 3632
                approach = (x + 8, y - 24)
            elif runtime.u8(0x7FE02C) == 0x77:
                x, y = 1728, 3232
                approach = (x, y + 24)
            else:
                x = y = None
            if x is not None:
                goal = {"kind": "waypoint", "x": approach[0], "y": approach[1], "tolerance": 4,
                        "scope": {"indoors": 0, "area": area}}
                objective = "Meet Impa at the occupied beach spawn."
        elif state["game_state"] == 0 and not state["indoors"] and flags.get("follower") == 1:
            # The checkpoint also stays set after the short exit back to the
            # village. An older saved campaign can return to the hole to try
            # the west passage. Reaching the docks is observed independently.
            needs_passage = (west_route and area in (0x23, 0x33)
                             and not self.memory["docks_passage"].get("complete"))
            if flags.get("part00", 0) & 2 and not needs_passage:
                objective = "Reach the forest glade and meet Farore."
                if area == 0x2A:
                    try:
                        locations = self.atlas.sprite_positions(area, 0, 0x73) if self.atlas else []
                    except ValueError as error:
                        # z3ed refuses a ROM whose placement metadata disagrees
                        # with its rows. The loaded sprite table is the game's own
                        # placement; use it while Farore is on screen.
                        self.memory["atlas_sprite_error"] = str(error).splitlines()[-2:]
                        locations = [(s["x"], s["y"]) for s in runtime.list_active_sprites()
                                     if s["type"] == 0x73]
                    if len(locations) == 1:
                        x, y = locations[0]
                        # Approaching the glade triggers automatic movement toward Farore.
                        approach = (x + 4, y + 62) if boat_route else (x, y + 20)
                        goal = {"kind": "waypoint", "x": approach[0], "y": approach[1], "tolerance": 5,
                                "scope": {"indoors": 0, "area": area}}
                    elif not locations and "atlas_sprite_error" in self.memory and state["y"] > 2790:
                        # Farore loads only near the clearing. Walk up the
                        # forest path from Secret Beach until she is in the table.
                        goal = {"kind": "waypoint", "x": state["x"], "y": 2780, "tolerance": 6,
                                "scope": {"indoors": 0, "area": area}}
                elif boat_route and area == DOCKS and (
                        self.memory.get("east_rail", {}).get("complete") or reached("boat-landing", capture)):
                    goal = self.next_area(state, 0x32)
                    objective = "Walk east from the lower pier to Secret Beach."
                else:
                    goal = self.next_area(state, 0x2A)
            else:
                goal = VILLAGE_CLIFF if area == 0x23 else self.next_area(state, 0x23)
                objective = "Cross into Wayward Village and drop from the cliff road."
        elif (boat_route and state["game_state"] == 2 and not state["indoors"] and area == 0x80
              and flags.get("follower") == 1 and not flags.get("story2", 0) & 4):
            # Farore_SW80_WaitForKydrog: A beside her (0x6C, 0xE8) ends the
            # peaceful beat and cues Kydrog's ambush.
            objective = "Talk to Farore in the glade."
            goal = {"kind": "waypoint", "x": 116, "y": 256, "tolerance": 6,
                    "scope": {"indoors": 0, "area": 0x80}}
        elif state["game_state"] == 0 and state["indoors"] and room == 0xFE:
            objective = "Climb the interior stair and leave the cave by its south exit."
            # Hole $80 lands in the walled east chamber. Its north stair leads to
            # the upper hall; the west chamber's stair (tile columns 30-31) and
            # the gap west of its bench reach the south exit. A straight line to
            # the exit door cannot get around these walls.
            leg = self.memory.get("cave_fe_leg", 0)
            while leg < len(CAVE_FE_WAYPOINTS):
                wx, wy = CAVE_FE_WAYPOINTS[leg]
                if max(abs(state["x"] - wx), abs(state["y"] - wy)) > 6:
                    break
                leg += 1
            self.memory["cave_fe_leg"] = leg
            if leg < len(CAVE_FE_WAYPOINTS):
                wx, wy = CAVE_FE_WAYPOINTS[leg]
                goal = {"kind": "waypoint", "x": wx, "y": wy, "tolerance": 4,
                        "scope": {"indoors": 1, "room": 0xFE}}
            else:
                goal = self.atlas.underworld_exit_goal(state) if self.atlas else None
        elif not state["indoors"]:
            marker = next((g for g in candidates if g.get("entrance_room")), None)
            if target_kind == "crystal":
                entry = next((d for d in progression_graph()["dungeon_item_timeline"].values()
                              if int(d["crystal_bit"], 16) == target), None)
                if entry:
                    marker = entry
            if target_kind == "item":
                entry = next((d for d in progression_graph()["dungeon_item_timeline"].values()
                              if target in d["acquired_inside"]), None)
                if entry:
                    marker = entry
                    objective = f"Look for {target.replace('_', ' ')} in {entry['name']}."
            stop_id = target if target_kind == "stop" else None
            if marker and not stop_id:
                stop_id = next((key.partition("_")[0] for key, entry in
                                progression_graph()["dungeon_item_timeline"].items()
                                if entry["entrance_room"] == marker["entrance_room"]), None)
            if not stop_id and candidates:
                stop_id = {"wisdom": "S1", "power": "S2", "courage": "S3",
                           "finale_breach": "FORTRESS"}.get(candidates[0]["id"])
                if (candidates[0]["id"] == "abyss_opening" and state["saved_world"] == 0x40
                        and "moon_pearl" not in capture["observer"]["inventory"]):
                    stop_id = "S0"
            if stop_id:
                record = self.stop_record(stop_id)
                if "fixture_room" in record:
                    goal = self.destination(runtime, state, "room", record["fixture_room"])
                    objective = f"Find the entrance to {record['name']}."
            elif marker:
                goal = self.destination(runtime, state, "room", int(marker["entrance_room"], 16))

        elif state["indoors"] and state["game_state"] > 0:
            # Respond to an immediate threat before attempting the next doorway.
            goal = self.explore_dungeon(runtime, state)
            if goal:
                objective = f"Explore room 0x{goal['destination']['room']:03X} through a matched door."

        if state["indoors"] and state["game_state"] > 0 and target_kind not in ("area", "room"):
            nearby = [s for s in runtime.list_active_sprites() if (s["type"], s["subtype"]) in encounter.HOSTILE
                      and abs(s["x"] - state["x"]) + abs(s["y"] - state["y"]) <= 48]
            if nearby and "sword" in capture["observer"]["inventory"]:
                combat = self.encounter(runtime, {"kind": "combat", "weapon": "sword"}, "Defend Link.", capacity)
                if "skill" in combat:
                    return combat
            chest_goals = encounter.available_chests(runtime, state)
            if chest_goals:
                visit = self.memory.setdefault("skipped_chests", [])
                for chest in chest_goals:
                    tag = [room, chest["chest_entry"]]
                    if tag in visit:
                        continue
                    pick = self.encounter(runtime, chest, "Open this visible chest.", capacity)
                    if "skill" in pick:
                        return pick
                    visit.append(tag)

        if goal is not None:
            self.memory["active_goal"] = goal
            result = self.walk(runtime, state, goal, objective, capacity)
            if result.get("status") == "reached" and goal["kind"] == "waypoint":
                if state["indoors"] and room == 0xFE:
                    self.memory["cave_fe_leg"] = self.memory.get("cave_fe_leg", 0) + 1
                    self.memory.pop("walk_plan", None)
                    return control("neutral", "next cave leg", objective, "Walk the next cave leg.", 1, 0)
                if area == 0x2A:
                    return control("neutral", "observe Farore", objective, "Check for the story conversation.", 18, 0)
                if area == 0x80 and boat_route and state["game_state"] == 2:
                    return control("a", "talk to Farore", objective, "Farore ends the peaceful beat.", 3, 30)
                sprites = runtime.list_active_sprites()
                impa = next((s for s in sprites if (s["type"], s["subtype"]) == (0x76, 0)), None)
                if impa:
                    attempt = self.memory.get("impa_approach", 0)
                    if attempt < 4:
                        self.memory["impa_approach"] = attempt + 1
                        dx, dy = impa["x"] - state["x"], impa["y"] - state["y"]
                        button = (("left" if dx < 0 else "right") if abs(dx) > abs(dy)
                                  else ("up" if dy < 0 else "down"))
                        return control(button, "approach NPC", objective, "Trigger Impa’s greeting.", 12, 3,
                                       {"sprite": impa["type"], "x": impa["x"], "y": impa["y"]})
                reason = "No greeting after reaching the staged NPC position."
            elif result.get("status") == "blocked":
                reason = result["evidence"]["reason"]
                recovery = self.try_recovery(runtime, state, goal, objective, capacity, timeout)
                if recovery:
                    return recovery
                if goal.get("atlas", {}).get("kind") == "dungeon_paired_door" and target_kind not in ("area", "room"):
                    record = self.memory["dungeon_exploration"][str(runtime.u8(0x7E010E))]
                    record["blocked_doors"].append([room, *goal["atlas"]["door_tile"]])
                    return control("neutral", "replan", reason, "Try another matched doorway.", 1, 0)
                if goal.get("atlas", {}).get("kind") == "overworld_seam":
                    self.memory.setdefault("rejected_seams", []).append(
                        [area, goal["destination"]["area"], [state["game_state"], state["crystals"]]])
                    self.memory.pop("walk_plan", None)
                    self.memory.pop("motor", None)
                    return control("neutral", "replan", reason, "Try another verified approach.", 1, 0)
            elif result.get("status") == "reached":
                self.memory.pop("walk_plan", None)
                return control("neutral", "observe transition", objective, "Check the new scene.", 1, 0)
            else:
                return result
        else:
            reason = "No source-backed controller route from the current scene."
            if self._atlas and self._atlas.geometry_issues:
                detail = next(iter(self._atlas.geometry_issues.values()))
                self.memory["geometry_issue"] = detail
                reason += " " + detail

        if self.model:
            return self.vision(png, history, timeout, objective)
        blocked = {"status": "blocked", "reason": f"{objective} {reason}"}
        if not goal:
            blocked["reason_code"] = "missing_navigation_goal"
        return blocked
