#!/usr/bin/env python3
"""Native Mesen2-OOS proof: Kydrog fight -> Farore rescue -> where Link lands.

Fixture, not an earned route: boots the seed save, gives a D7-stage kit, enters
the Dragon Ship (entrance $35, room $0D6) and drops Link into the boss room
$0A4 just inside the south door. A small bot walks toward Kydrog and swings.
Hearts are refilled while fighting (stated in the report).

Records per frame-step: Kydrog action/phase/HP/speed/height, Link HP, and
captures each beat (arrival, phases, intervention, death rise, crystal,
Farore, departure, landing). Runs inside NativeSession on a private ROM copy.
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Tests" / "native"))
import suite_runner as sr  # noqa: E402
from seed_save import DEFAULT_SEED, require_seed  # noqa: E402

M = dict(
    MODULE=0x7E0010, SUB=0x7E0011, BRIGHT=0x7E0013, ROOM=0x7E00A0, PREV_ROOM=0x7E00A2,
    SUBSUB=0x7E00B0, LINK_Y=0x7E0020, LINK_X=0x7E0022, DIR=0x7E002F, AREA=0x7E008A,
    DUNGEON=0x7E040C, MSG=0x7E1CF0, ENTR=0x7E010E,
    GAMESTATE=0x7EF3C5, CRYSTALS=0x7EF37A, HP_MAX=0x7EF36C, HP_CUR=0x7EF36D,
    SWORD=0x7EF359, SHIELD=0x7EF35A, ARMOR=0x7EF35B, WORLD=0x7EF3CA, FOLLOWER=0x7EF3CC,
)
SPR = dict(Y=0x0D00, X=0x0D10, YH=0x0D20, XH=0x0D30, YSPD=0x0D40, XSPD=0x0D50, ACT=0x0D80,
           FRAME=0x0D90, MISCB=0x0DB0, STATE=0x0DD0, TIMERA=0x0DF0, KIND=0x0E20,
           SUBTYPE=0x0E30, NBROAM=0x0E40, HP=0x0E50, TIMERD=0x0EE0, HEIGHT=0x0F70, ZSPD=0x0F80)

ROOM_A4_X, ROOM_A4_Y = 0x0800, 0x1400  # room $A4: column 4, row 10
ROOM_B4_X, ROOM_B4_Y = 0x0800, 0x1600  # room $B4: column 4, row 11 (north door -> $A4)


def require(ok: bool, msg: str) -> None:
    if not ok:
        raise AssertionError(msg)


class Proof(sr.MesenRuntime):
    def __init__(self, rom: Path, work: Path, out: Path, seed: Path):
        super().__init__(rom, work, require_seed(seed, what="the Kydrog proof"), 2400.0, max_run=2400.0)
        self._blk = None
        self.out = out
        self.shots: list[dict] = []

    def w16(self, a: int, v: int) -> None:
        self.w8(a, v & 0xFF)
        self.w8(a + 1, (v >> 8) & 0xFF)

    def refresh(self) -> None:
        """One block read of the sprite tables ($0D00-$0FFF) per step."""
        self._blk = bytes(self.bridge.read_block(0x7E0D00, 0x300) or b"")

    def spr(self, field: str, slot: int) -> int:
        if self._blk is not None and len(self._blk) == 0x300:
            return self._blk[SPR[field] - 0x0D00 + slot]
        return self.u8(0x7E0000 + SPR[field] + slot)

    def step(self, count: int = 1, buttons: str = "") -> None:
        self._blk = None
        super().step(count, buttons)

    def spr16(self, lo: str, hi: str, slot: int) -> int:
        return self.spr(lo, slot) | (self.spr(hi, slot) << 8)

    def snap(self, name: str, label: str, extra: dict | None = None) -> dict:
        self._pause()
        png = self.screenshot()
        path = self.out / f"{name}.png"
        path.write_bytes(png)
        rec = {"name": name, "label": label, "path": str(path), "probe": self.probe(), **(extra or {})}
        if getattr(self, "scene_dir", None):
            rec["scene"] = self.scene_dump(name, label)
        self.shots.append(rec)
        print(f"SNAP {name}: {json.dumps(rec['probe'])} {json.dumps(extra or {})}", flush=True)
        return rec

    def scene_dump(self, name: str, label: str) -> str:
        """Same paused frame as the PNG: VRAM/CGRAM/OAM/WRAM + raw picture for Scripts/QA/scene_check.py."""
        sys.path.insert(0, str(REPO / "Scripts" / "QA"))
        import hashlib
        import scene_check
        meta = {"frame": self._frames(), "label": label, "provenance": "fixture",
                "cart_sha256": hashlib.sha256(self.rom.read_bytes()).hexdigest(),
                "start": {"driver": "Tests/native/kydrog_farore_proof.py", "seed": str(self.seed)}}
        dump = scene_check.capture_mesen(self.bridge, self.bridge.screenshot(), meta)
        return str(dump.write(self.scene_dir / f"{name}.scene.gz"))

    def boot_file(self) -> None:
        self.open()
        fs = self.open_file_select()
        require(fs.get("module") == 0x01, f"File select did not open: {fs}")
        self.tap("Start", 6, 16)
        for _ in range(40):
            mod = self.u8(M["MODULE"])
            if mod in sr.PLAYABLE:
                break
            if mod == 0x1B:
                self._leave_spawn_select()
            elif mod in (0x01, 0x0D):
                self.tap("Start", 6, 12)
            elif self.u8(0x7E1CD8) != 0 or mod == 0x0E:
                self.tap("A", 6, 10)
            else:
                self.step(16)
        self._until(lambda: self._is_settled_playable(quiet_message=False), 1200, 8)
        if self.u8(M["MODULE"]) == 0x0E:
            self.close_message(dismiss_followups=True)

    def d7_kit(self) -> None:
        self._pause()
        self.w8(M["GAMESTATE"], 2)
        self.w8(M["CRYSTALS"], self.u8(M["CRYSTALS"]) & ~0x08 & 0xFF)
        self.w8(M["HP_MAX"], 0x50)
        self.w8(M["HP_CUR"], 0x50)
        self.w8(M["SWORD"], 3)
        self.w8(M["SHIELD"], 2)
        self.w8(M["FOLLOWER"], 0)
        self.w8(M["WORLD"], 0)
        self.w8(0x7E02B2, 0)  # no mask form
        self.w8(0x7EF356, 1)  # Flippers (owned before D7; the cove-to-ship route swims)

    def drop_into_boss_room(self) -> None:
        """Enter $0A4 naturally via $0B4's north door (Module07_15 warp to $B4, then hold Up).

        Avoids the old SUB=7 falling-transition poke that left $0600-$060E un-clamped
        and $AA=1, causing 1:1 camera drift across adjacent quadrants.
        """
        self._pause()
        # Seed Module07_15_WarpPad target record ($7EC9EE..$7EC9F7) so $B4 lands
        # cleanly in its NW quadrant (e2=0x800, quad=(0,0)) right below the north door.
        self.w16(M["PREV_ROOM"], 0x00D6)
        self.w16(M["ROOM"], 0x00B4)
        self.w8(0x7EC9EE, 0xB4)
        self.w8(0x7EC9EF, 0x00)
        self.w8(0x7EC9F4, 0x02)
        self.w8(0x7EC9F5, 120)
        self.w8(0x7EC9F7, 72)
        self.w8(0x7E0024, 0)
        self.w8(0x7E0025, 0)
        self.w8(0x7E00EE, 0)
        self.w8(M["SUBSUB"], 0)
        self.w8(M["SUB"], 0x15)  # Module07_15_WarpPad initializes $0600..$060E cleanly
        for _ in range(240):
            if (self.u8(M["MODULE"]) == 0x07 and self.u8(M["SUB"]) == 0
                    and self.u16(M["ROOM"]) == 0x00B4 and self.u8(M["BRIGHT"]) == 0x0F):
                break
            self.step(4)
        require(self.u16(M["ROOM"]) == 0x00B4, f"did not reach $B4: room={self.u16(M['ROOM']):04X}")
        # Walk UP through $B4's north boss door directly into $A4 SW quadrant.
        self.step(8)
        for _ in range(180):
            if (self.u8(M["MODULE"]) == 0x07 and self.u8(M["SUB"]) == 0
                    and self.u16(M["ROOM"]) == 0x00A4 and self.u8(M["BRIGHT"]) == 0x0F):
                break
            self.step(4, "Up")
        require(self.u16(M["ROOM"]) == 0x00A4, f"did not enter $A4 via $B4 north door: room={self.u16(M['ROOM']):04X}")
        # Let door-entry settling finish cleanly; camera $0600..$060E/$E2/$E8/$AA=2 are now 100% live-native.
        self.step(30)
        require(self.u16(M["ROOM"]) == 0x00A4, f"left $A4 after entry settle: {self.u16(M['ROOM']):04X}")

    def kydrog_slot(self) -> int | None:
        for s in range(16):
            if self.spr("KIND", s) == 0xCB and self.spr("STATE", s) != 0:
                return s
        return None

    def sample(self, k: int) -> dict:
        return {
            "act": self.spr("ACT", k), "phase": self.spr("MISCB", k), "hp": self.spr("HP", k),
            "state": self.spr("STATE", k), "xspd": self.spr("XSPD", k), "yspd": self.spr("YSPD", k),
            "height": self.spr("HEIGHT", k), "zspd": self.spr("ZSPD", k), "frame": self.spr("FRAME", k),
            "x": self.spr16("X", "XH", k), "y": self.spr16("Y", "YH", k),
            "link_x": self.u16(M["LINK_X"]), "link_y": self.u16(M["LINK_Y"]),
            "link_hp": self.u8(M["HP_CUR"]),
            "stalfos": sum(1 for s in range(16) if self.spr("KIND", s) in (0xA7, 0x85, 0x7C, 0x02)
                           and self.spr("STATE", s) != 0),
        }

    def gfx_dump(self, k: int) -> dict:
        """Why Kydrog is or is not visible: loader state, VRAM, SP-4, OAM."""
        self._pause()
        oam = bytes(self.bridge.read_block(0, 544, "SnesSpriteRam") or b"")
        vram_5800 = bytes(self.bridge.read_block(0x5800 * 2, 64, "SnesVideoRam") or b"")
        vram_5400 = bytes(self.bridge.read_block(0x5400 * 2, 64, "SnesVideoRam") or b"")
        cg = bytes(self.bridge.read_block(0x180, 32, "SnesCgRam") or b"")
        kx = self.spr16("X", "XH", k) - self.u16(0x7E00E2)
        ky = self.spr16("Y", "YH", k) - self.u16(0x7E00E8)
        near = []
        for i in range(128):
            x, y, c, a = oam[i * 4:i * 4 + 4] if len(oam) >= 512 else (0, 0, 0, 0)
            if y < 0xE0:
                near.append([i, x, y, c, a])
        return {
            "vram_state": self.u8(0x7F5AF5), "mode": self.u8(0x7F5AF6),
            "pal_applied": self.u8(0x7F5AF9), "stage_end": self.u8(0x7F5AFA),
            "kydrog_screen": [kx, ky], "oam_visible": near[:48], "spr_gfx_0dc0": self.spr("FRAME", k) and self.u8(0x7E0DC0 + k), "spr_gfx": self.u8(0x7E0DC0 + k), "cam_e2_e8": [self.u16(0x7E00E2), self.u16(0x7E00E8)], "cam_e0_e6": [self.u16(0x7E00E0), self.u16(0x7E00E6)], "wram_oam_0800": bytes(self.bridge.read_block(0x7E0800, 128) or b"").hex(),
            "vram_5800_nonzero": sum(1 for b in vram_5800 if b), "vram_5400_nonzero": sum(1 for b in vram_5400 if b),
            "cgram_sp4": cg.hex(), "wram_sp4": bytes(self.u8(0x7EC680 + i) for i in range(32)).hex(),
            "spr_oam_count": self.spr("NBROAM", k), "spr_gfxprops": self.u8(0x7E0F50 + k),
        }

    def drive_to(self, x: int, y: int, max_frames: int = 1200, tol: int = 6) -> dict:
        """Hold the D-pad toward world (x, y) (Link's $22/$20). Records swimming."""
        swam = 0
        last, still = None, 0
        for f in range(0, max_frames, 4):
            if self.u8(M["MODULE"]) == 0x0E:
                self.tap("A", 4, 8)
                continue
            lx, ly = self.u16(M["LINK_X"]), self.u16(M["LINK_Y"])
            if self.u8(0x7F5FBB):  # an arrival scene took control (Lyra Ship notch): stop steering
                return {"ok": True, "scene": True, "frames": f, "swim_frames": swam, "link": [lx, ly],
                        "area": self.u8(M["AREA"]), "swimming": self.u8(0x7E005D) == 4}
            dx, dy = x - lx, y - ly
            if abs(dx) <= tol and abs(dy) <= tol:
                return {"ok": True, "frames": f, "swim_frames": swam, "link": [lx, ly], "area": self.u8(M["AREA"])}
            if self.u8(0x7E005D) == 0x04:
                swam += 4
            b = []
            if abs(dx) > tol:
                b.append("Right" if dx > 0 else "Left")
            if abs(dy) > tol:
                b.append("Down" if dy > 0 else "Up")
            pos = (lx, ly)
            still = still + 4 if pos == last else 0
            last = pos
            if still >= 48 and len(b) == 2:  # a corner pins one axis: try each axis alone
                b = [b[(f // 48) % 2]]
            self.step(4, ",".join(b))
        return {"ok": False, "frames": max_frames, "swim_frames": swam,
                "link": [self.u16(M["LINK_X"]), self.u16(M["LINK_Y"])], "area": self.u8(M["AREA"])}

    def bot_input(self, k: int) -> str:
        kx = self.spr16("X", "XH", k) + 8
        ky = self.spr16("Y", "YH", k) + 8
        lx = self.u16(M["LINK_X"]) + 8
        ly = self.u16(M["LINK_Y"]) + 12
        dx, dy = kx - lx, ky - ly
        if dx > 0x7FFF:
            dx -= 0x10000
        if dy > 0x7FFF:
            dy -= 0x10000
        btn = []
        if abs(dx) >= abs(dy):
            btn.append("Right" if dx > 0 else "Left")
        else:
            btn.append("Down" if dy > 0 else "Up")
        if abs(dx) < 28 and abs(dy) < 28:
            return btn[0] + ",B"
        return btn[0]


# Cove -> Lyra Ship (decisions.org "D7 cove-to-ship: swim with Flippers").
# World targets for Link's $22/$20, read off 03_cove_to_ship_route.png.
ROUTE = [
    ("bay", 0x0E7D, 0x0CF5, "swim1"),
    ("mid", 0x0DF1, 0x0CB2, "swim1"),
    ("tip", 0x0DA1, 0x0C83, "walk"),
    ("bar1", 0x0D4C, 0x0CA8, "walk"),
    ("bar2", 0x0CE8, 0x0CEE, "walk"),
    ("bar3", 0x0C73, 0x0CE4, "walk"),
    ("bar4", 0x0C11, 0x0CAA, "walk"),
    ("pier", 0x0B81, 0x0CAA, "walk"),
    ("gap", 0x0B71, 0x0C58, "swim2"),
    ("notch", 0x0B64, 0x0C04, "wade"),
    ("deck", 0x0B34, 0x0C04, "board_deck"),
]
SHOTS = {"bay": ("15_swim1", "Swim 1: $B7 bay toward the $B6 tip"),
         "tip": ("16_b6_tip", "Ashore on the $B6 sandbar tip"),
         "pier": ("17_pier_farore_waits", "Pier end: Farore waits on the Lyra Ship deck"),
         "gap": ("18_swim2", "Swim 2: pier to the starboard shallows"),
         "notch": ("18b_notch_no_trigger", "In starboard shallow water: cutscene must NOT fire yet")}


def snap_line(rt: "Proof", seen: dict) -> None:
    """Capture each Farore line once (story batch v2), then close it with A."""
    msg = rt.u16(M["MSG"])
    key = f"line_{msg:04X}"
    if key not in seen:
        seen[key] = msg
        rt.step(150)
        rt.snap(f"line_{msg:04X}", f"Farore line ${msg:04X}", {"message": msg, "area": rt.u8(M["AREA"])})
    rt.tap("A", 4, 8)


def ship_route(rt: "Proof") -> dict:
    res: dict = {"legs": {}}
    for name, x, y, kind in ROUTE:
        if rt.u8(0x7F5FBB):  # ship scene started (Link froze in the notch)
            break
        leg = rt.drive_to(x, y)
        leg["kind"] = kind
        res["legs"][name] = leg
        print("LEG", name, json.dumps(leg), flush=True)
        if name in SHOTS:
            rt.snap(*SHOTS[name], {"leg": leg, "swimming": rt.u8(0x7E005D) == 4,
                                   "cove_flags": rt.u8(0x7EF4E1), "sheet3": rt.u8(0x7EC2FF)})
        if not leg["ok"]:
            res["stuck"] = name
            return res
    seen: dict[str, int] = {}
    for g in range(0, 1200, 4):
        stage, phase = rt.u8(0x7F5FBB), rt.u8(0x7F5FBD)
        if rt.u8(M["MODULE"]) == 0x0E:
            snap_line(rt, seen)
            continue
        if stage == 2 and phase == 4 and "call" not in seen:
            seen["call"] = g
            rt.step(20)
            rt.snap("19_farore_calls", "Farore calls the King of Red Lions at the starboard rail gap",
                    {"area": rt.u8(M["AREA"]), "link": [rt.u16(0x7E0022), rt.u16(0x7E0020)]})
        if stage == 2 and phase == 5 and "sail" not in seen and rt.u16(0x7F5FBE) < 0x50:
            seen["sail"] = g
            rt.snap("20_korl_sails_in", "The King of Red Lions sails in from the open sea",
                    {"boat_offx": rt.u16(0x7F5FBE), "anchor_dir": rt.u8(0x7FF3DD)})
        if stage == 2 and phase == 6 and "moored" not in seen:
            seen["moored"] = g
            rt.step(16)
            rt.snap("21_korl_moored", "Moored beside Link in the notch",
                    {"anchor_x": rt.u16(0x7FF3DE), "anchor_y": rt.u16(0x7FF3E0), "anchor_dir": rt.u8(0x7FF3DD)})
        if seen and stage == 0:
            seen["released"] = g
            rt.step(8)
            rt.snap("22_first_meeting_done", "Control returns: KoRL met and moored, Farore on deck", {
                "korl_unlocked": rt.u8(0x7EF439), "cove_flags": rt.u8(0x7EF4E1),
                "has_anchor": rt.u8(0x7FF3DB), "cutscene": rt.u8(0x7EF303)})
            break
        rt.step(4)
    res["ship"] = seen
    if "released" in seen:
        # Step out the starboard rail gap into the shallow water notch and approach
        # the deep-water KoRL mooring ($0B78, $0BC0) within +/-28 px before pressing R.
        rt.drive_to(0x0B64, 0x0C04, max_frames=240, tol=8)
        rt.drive_to(0x0B78, 0x0BD4, max_frames=240, tol=8)
        rt.step(10, "R")
        rt.step(60)
        mounted = rt.u8(0x7FF3D4)
        state = rt.u8(0x7E005D)
        rt.snap("23_board_korl", "R: Link boards the King of Red Lions", {
            "korl_mounted": mounted, "link_state": state,
            "link": [rt.u16(0x7E0022), rt.u16(0x7E0020)],
        })
        require(mounted == 1 and state == 4, f"KoRL did not stay mounted after 60f: mounted={mounted} state={state}")
    return res


def run(rom: Path, work: Path, out: Path, seed: Path, max_frames: int, hp1: bool = False) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    rt = Proof(rom, work, out, seed)
    report: dict = {"rom": str(rom), "rom_sha256": sr.sha256_file(rom), "fixture": [
        "seed save slot 1; GameState 2; Crystal D7 cleared; 10 hearts; sword 3 (shortens the fight); shield 2",
        "entrance $35 -> room $0D6, then falling transition into $0A4 inside the south door",
        "hearts refilled to full every ~64 frames while Link has control",
    ]}
    trace: list[dict] = []
    seen_actions: collections.Counter = collections.Counter()
    milestones: dict[str, int] = {}
    try:
        rt.boot_file()
        rt.d7_kit()
        rt.enter_entrance(0x35, 0x00D6)
        rt.d7_kit()
        rt.drop_into_boss_room()
        k = None
        for _ in range(60):
            k = rt.kydrog_slot()
            if k is not None:
                break
            rt.step(2)
        require(k is not None, "Kydrog ($CB) did not spawn in $0A4")
        report["kydrog_slot"] = k
        if hp1:
            rt._pause()
            rt.w8(0x7E0DB0 + k, 2)  # phase 2
            rt.w8(0x7E0E50 + k, 1)  # one hit left
            report["fixture"].append("Kydrog set to phase 2 with HP 1 on spawn (fixture, not the earned fight)")
        report["kydrog_subtype"] = rt.spr("SUBTYPE", k)
        rt.snap("01_arrival", "Arrival in $0A4: Kydrog intro pose", rt.sample(k))
        rt.step(60)
        report["gfx_after_60f"] = rt.gfx_dump(k)
        print("GFX", json.dumps(report["gfx_after_60f"]), flush=True)
        rt.snap("01b_arrival_60f", "Arrival + 60 frames", rt.sample(k))

        frame = 0
        last = None
        while frame < max_frames:
            mod, sub = rt.u8(M["MODULE"]), rt.u8(M["SUB"])
            rt.refresh()
            if rt.spr("KIND", k) != 0xCB or rt.spr("STATE", k) == 0:
                break
            s = rt.sample(k)
            s["f"] = frame
            trace.append(s)
            seen_actions[s["act"]] += 1
            key = (s["phase"], s["act"])
            if s["phase"] == 0 and s["act"] in (1, 2, 3, 4, 5) and "phase0_walk" not in milestones and frame > 120:
                milestones["phase0_walk"] = frame
                rt.snap("02_phase0", "Phase 0 fight", s)
                report["gfx_phase0"] = rt.gfx_dump(k)
                print("GFX0", json.dumps(report["gfx_phase0"]), flush=True)
            if s["phase"] == 1 and "phase1" not in milestones:
                milestones["phase1"] = frame
                rt.snap("03_phase1_taunt", "Phase 1 begins (taunt)", s)
            if s["act"] == 0x0D and "intervention" not in milestones:
                milestones["intervention"] = frame
                rt.step(40)
                rt.snap("04_intervention", "Farore intervention (action $0D)", rt.sample(k))
            if s["phase"] == 2 and s["act"] == 1 and "phase2" not in milestones:
                milestones["phase2"] = frame
                rt.snap("05_phase2", "Phase 2 fight", s)
            if s["act"] == 0x09 and "death" not in milestones:
                milestones["death"] = frame
                rt.step(70)
                rt.snap("06_death_rise", "Death: spirit rise", rt.sample(k))
            if s["state"] == 0x04 and "explode" not in milestones:
                milestones["explode"] = frame
            if last != key:
                last = key
            if frame % 63 == 0 and s["act"] not in (0x09,):
                rt.w8(M["HP_CUR"], rt.u8(M["HP_MAX"]))
            buttons = "" if s["act"] in (0x09, 0x0D) or s["state"] != 0x09 else rt.bot_input(k)
            if buttons.startswith("Down") and s["link_y"] >= ROOM_A4_Y + 0x1B0:
                buttons = "Up" + buttons[4:]  # hold the bot inside $A4 (do not leave by the south door)
            if mod == 0x0E:
                buttons = "A" if frame % 8 < 4 else ""
            rt.step(3, buttons)
            frame += 3
        report["fight_frames"] = frame
        report["milestones"] = milestones
        report["actions_seen"] = {f"{a:02X}": n for a, n in sorted(seen_actions.items())}

        # After Kydrog: heart container, crystal, Farore ceremony, exit.
        post: dict[str, int] = {}
        for f in range(0, 6000, 4):
            mod, sub = rt.u8(M["MODULE"]), rt.u8(M["SUB"])
            rt.refresh()
            if f % 64 == 0 and mod == 0x07 and sub == 0:
                rt.w8(M["HP_CUR"], rt.u8(M["HP_MAX"]))
            if f % 600 == 0 and "crystal" not in post:
                live = [[sl, rt.spr("KIND", sl), rt.spr("STATE", sl), rt.spr("ACT", sl)]
                        for sl in range(16) if rt.spr("STATE", sl)]
                anc = [rt.u8(0x7E0C4A + a) for a in range(10)]
                rt.snap(f"post_{f:04d}", f"After death +{f}f", {
                    "sprites": live, "ancillae": anc, "boss_flag_0403": rt.u8(0x7E0403),
                    "tag1": rt.u8(0x7E00AE), "tag2": rt.u8(0x7E00AF), "shutter_0468": rt.u16(0x7E0468)})
            # Walk toward any heart/crystal: step up-left toward room centre of lower-left quadrant.
            if mod == 0x07 and sub == 0 and "crystal" not in post:
                # look for heart container ($EA) or the falling crystal (ancilla $29)
                tgt = None
                for s in range(16):
                    if rt.spr("KIND", s) == 0xEA and rt.spr("STATE", s) != 0:
                        tgt = (rt.spr16("X", "XH", s), rt.spr16("Y", "YH", s))
                if tgt is None:
                    for a in range(10):
                        if rt.u8(0x7E0C4A + a) in (0x29, 0x3E):  # $29 milestone item (crystal)
                            tgt = (rt.u8(0x7E0C04 + a) | (rt.u8(0x7E0C18 + a) << 8),
                                   rt.u8(0x7E0BFA + a) | (rt.u8(0x7E0C0E + a) << 8))
                if tgt is not None:
                    dx = tgt[0] - rt.u16(M["LINK_X"])
                    dy = tgt[1] - rt.u16(M["LINK_Y"])
                    bx = "Right" if dx > 2 else "Left" if dx < -2 else ""
                    by = "Down" if dy > 2 else "Up" if dy < -2 else ""
                    # alternate axes so a wall on one axis does not pin Link
                    b = (bx or by) if (f // 32) % 2 == 0 else (by or bx)
                    rt.step(4, b)
                    continue
            if mod == 0x07 and sub == 0x18 and "crystal" not in post:
                post["crystal"] = f
                rt.step(60)
                rt.snap("07_crystal", "Crystal ceremony begins (Module07_18)",
                        {"gamestate": rt.u8(M["GAMESTATE"]), "crystals": rt.u8(M["CRYSTALS"])})
            maiden = None
            for s in range(16):
                if rt.spr("KIND", s) == 0xAB and rt.spr("STATE", s) != 0:
                    maiden = s
            if maiden is not None:
                st = rt.spr("ACT", maiden)
                if st >= 3 and "farore" not in post:
                    post["farore"] = f
                    rt.step(30)
                    rt.snap("08_farore_emerges", "Farore emerges from the crystal", {"stage": st})
                if st == 7 and "depart" not in post:
                    post["depart"] = f
                    rt.step(24)
                    rt.snap("10_departure", "Stage 7 departure shimmer", {"stage": rt.spr("ACT", maiden)})
            if mod == 0x0E and "speech" not in post:
                post["speech"] = f
                rt.step(90)
                rt.snap("09_farore_speech", "Farore speech", {"message": rt.u16(M["MSG"])})
            if mod == 0x0E:
                rt.tap("A", 4, 8)
                continue
            if "depart" in post and mod in (0x09, 0x07) and sub == 0 and rt.u8(M["BRIGHT"]) == 0x0F \
                    and (mod == 0x09 or rt.u16(M["ROOM"]) != 0xA4):
                post["landed"] = f
                rt.step(30)
                rt.snap("11_landing", "Where Link lands after the rescue", {
                    "module": mod, "area": rt.u8(M["AREA"]), "room": rt.u16(M["ROOM"]),
                    "world": rt.u8(M["WORLD"]), "gamestate": rt.u8(M["GAMESTATE"]),
                    "crystals": rt.u8(M["CRYSTALS"]), "follower": rt.u8(M["FOLLOWER"])})
                # D7 escape to the $B7 cove: follow the arrival until control returns.
                if mod == 0x09 and rt.u8(M["AREA"]) == 0xB7:
                    for g in range(900):
                        phase, stage = rt.u8(0x7F5FBD), rt.u8(0x7F5FBB)
                        if rt.u8(M["MODULE"]) == 0x0E:
                            snap_line(rt, post)
                            continue
                        if stage and phase == 1 and "beside" not in post:
                            post["beside"] = f + 4 * g
                            rt.step(8)
                            rt.snap("12_cove_farore_beside", "Cove: Link wakes on the sand, Farore beside him",
                                    {"link": [rt.u16(0x7E0022), rt.u16(0x7E0020)]})
                        if stage and phase == 2 and "rise" not in post:
                            post["rise"] = f + 4 * g
                            rt.step(24)
                            rt.snap("13_cove_farore_rises", "Farore rises and goes ahead to the Lyra Ship")
                        if stage == 0:
                            post["released"] = f + 4 * g
                            rt.step(8)
                            rt.snap("14_cove_released", "Control returns on the cove sand (no boat here)", {
                                "korl_unlocked": rt.u8(0x7EF439), "cove_flags": rt.u8(0x7EF4E1),
                                "cutscene": rt.u8(0x7EF303), "link": [rt.u16(0x7E0022), rt.u16(0x7E0020)]})
                            break
                        rt.step(4)
                    if "released" in post:
                        post["route"] = ship_route(rt)
                break
            rt.step(4)
        report["post"] = post
        report["final"] = rt.probe()
        report["final"].update({"gamestate": rt.u8(M["GAMESTATE"]), "crystals": rt.u8(M["CRYSTALS"]),
                                "world": rt.u8(M["WORLD"]), "follower": rt.u8(M["FOLLOWER"])})
    except Exception as exc:  # keep partial evidence
        report["error"] = f"{type(exc).__name__}: {exc}"
        try:
            rt.snap("99_error", "State at error")
        except Exception:
            pass
    finally:
        report["shots"] = rt.shots
        (out / "trace.json").write_text(json.dumps(trace))
        (out / "report.json").write_text(json.dumps(report, indent=2))
        rt.close()
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True)
    ap.add_argument("--seed", type=Path, default=DEFAULT_SEED)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--max-frames", type=int, default=14000)
    ap.add_argument("--kydrog-hp1", action="store_true",
                    help="fixture: Kydrog phase 2 with HP 1 on spawn, so the run reaches the exit")
    ap.add_argument("--scene-check", type=Path,
                    help="also write a Scripts/QA/scene_check.py dump (.scene.gz) for every snap into this folder")
    a = ap.parse_args()
    if a.scene_check:
        a.scene_check.mkdir(parents=True, exist_ok=True)
        Proof.scene_dir = a.scene_check.resolve()
    r = run(a.rom.resolve(), a.work.resolve(), a.out.resolve(), a.seed, a.max_frames, a.kydrog_hp1)
    print(json.dumps({k: v for k, v in r.items() if k != "shots"}, indent=2))
    return 0 if "error" not in r else 1


if __name__ == "__main__":
    raise SystemExit(main())
