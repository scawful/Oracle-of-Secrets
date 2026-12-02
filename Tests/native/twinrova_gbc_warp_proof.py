#!/usr/bin/env python3
"""Headless Mesen2-OOS runtime & visual proof for Twinrova Eon Abyss ($7EF3CA==$40)
Boss Warp, D5 Boss-Threshold Continue Checkpoint ($00BD -> $00AD -> $00AC),
Victory/Exit/Post-Defeat LW Restore, and Mirror Mirage + Twin Elemental Prisms.

Runs inside NativeSession (`heavy_lock.py` lane=mesen) on a private ROM copy;
never modifies Roms/ or live saves.
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import sys
import time

from PIL import Image, ImageDraw

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Tests" / "native"))
import suite_runner as sr  # noqa: E402
from seed_save import DEFAULT_SEED, require_seed  # noqa: E402

ADDR = {
    "MODULE": 0x7E0010,
    "SUB": 0x7E0011,
    "BRIGHT": 0x7E0013,
    "FRAME": 0x7E001A,
    "INDOORS": 0x7E001B,
    "LINK_Y": 0x7E0020,
    "LINK_X": 0x7E0022,
    "AREA": 0x7E008A,
    "MSG_SUB": 0x7E1CD8,
    "ROOM": 0x7E00A0,
    "PREV_ROOM": 0x7E00A2,
    "SUBSUB": 0x7E00B0,
    "LINK_GFX": 0x7E00BC,
    "MASK": 0x7E02B2,
    "ROOM_FLAGS_LO": 0x7E0402,
    "ROOM_FLAGS_HI": 0x7E0403,
    "DUNGEON": 0x7E040C,
    "RESPAWN": 0x7E04AA,
    "ENTRANCE": 0x7E010E,
    "CONT": 0x7E010A,
    "AA1": 0x7E0AA1,
    "AA2": 0x7E0AA2,
    "AB6": 0x7E0AB6,
    "GAMESTATE": 0x7EF3C5,
    "SPAWNPT": 0x7EF3C8,
    "WORLD": 0x7EF3CA,
    "FOLLOWER": 0x7EF3CC,
    "CRYSTALS": 0x7EF37A,
    "HP_MAX": 0x7EF36C,
    "HP_CUR": 0x7EF36D,
    "HURTME": 0x7E0373,
    "NOPAIN": 0x7E037B,
    "SWIM_FIRE_ROD": 0x7EF347,
    "ICE_ROD": 0x7EF348,
    "BOMBS": 0x7EF343,
    "SWORD": 0x7EF359,
    "AC_FLAGS_HI": 0x7EF159,
    "AD_FLAGS_HI": 0x7EF15B,
    "SPR_Y_LO": 0x7E0D00,
    "SPR_X_LO": 0x7E0D10,
    "SPR_Y_HI": 0x7E0D20,
    "SPR_X_HI": 0x7E0D30,
    "SPR_ACTION": 0x7E0D80,
    "SPR_STATE": 0x7E0DD0,
    "SPR_KIND": 0x7E0E20,
    "SPR_SUBTYPE": 0x7E0E30,
    "SPR_HP": 0x7E0E50,
    "SPR_MISCD": 0x7E0E90,
    "SPR_TIMERD": 0x7E0EE0,
}


def require(ok: bool, msg: str) -> None:
    if not ok:
        raise AssertionError(msg)


class TwinrovaProofRuntime(sr.MesenRuntime):
    def __init__(self, rom: Path, work: Path, artifacts_dir: Path, syms: dict[str, int],
                 deadline: float = 600.0, *, seed: Path = DEFAULT_SEED):
        super().__init__(rom, work, require_seed(seed, what="the Twinrova proof"), deadline)
        self.artifacts_dir = artifacts_dir
        self.syms = syms
        self.captures: dict[str, bytes] = {}

    def sym(self, name: str) -> int:
        for k in (name, f"Oracle_{name}"):
            if k in self.syms:
                return self.syms[k]
        raise KeyError(name)

    def boot_new_game(self, slot: int = 1) -> dict:
        self.open()
        fs = self.open_file_select()
        require(fs.get("module") == 0x01, f"File select did not open: {fs}")
        for _ in range(max(0, slot - 1)):
            self.tap("Down", 4, 10)
        self.tap("Start", 6, 16)
        for _ in range(28):
            mod = self.u8(ADDR["MODULE"])
            if mod in sr.PLAYABLE:
                break
            if mod == 0x0D:
                self.tap("Start", 6, 16)
            elif mod == 0x01:
                self.tap("Start", 6, 12)
                if self.u8(ADDR["MODULE"]) == 0x01:
                    self.tap("A", 6, 12)
            elif mod == 0x1B:
                self._leave_spawn_select()
            elif self.u8(ADDR["MSG_SUB"]) != 0 or mod == 0x0E:
                self.tap("A", 6, 10)
            else:
                self.step(16)
        self._until(lambda: self._is_settled_playable(quiet_message=False), 1200, 8)
        if self.u8(ADDR["MODULE"]) == 0x0E or self.u8(ADDR["MSG_SUB"]) != 0:
            self.close_message(dismiss_followups=True)
        return self.probe(shot=True)

    def w16(self, addr: int, val: int) -> None:
        self.w8(addr, val & 0xFF)
        self.w8(addr + 1, (val >> 8) & 0xFF)

    def snap(self, name: str, label: str) -> dict:
        self._pause()
        png = self.screenshot()
        black, solid = sr.leading_black_scanlines(png)
        require(not solid and black == 0, f"{name}: black/blank frame ({black=}, {solid=})")
        require(self.u8(ADDR["BRIGHT"]) == 0x0F, f"{name}: INIDISP={self.u8(ADDR['BRIGHT']):02X}")
        self.captures[name] = png
        out = self.artifacts_dir / f"{name}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(png)
        p = self.probe()
        p.update({
            "tm": self.u8(0x7E001C),
            "ts": self.u8(0x7E001D),
            "tmw": self.u8(0x7E001E),
            "invis": self.u8(0x7E004B),
            "layer": self.u8(0x7E00EE),
            "e0": self.u16(0x7E00E0),
            "e2": self.u16(0x7E00E2),
            "e6": self.u16(0x7E00E6),
            "e8": self.u16(0x7E00E8),
            "spr0_st": self.u8(ADDR["SPR_STATE"]),
            "spr0_xy": [self.u8(ADDR["SPR_X_LO"]) | (self.u8(ADDR["SPR_X_HI"]) << 8),
                        self.u8(ADDR["SPR_Y_LO"]) | (self.u8(ADDR["SPR_Y_HI"]) << 8)],
            "oam_head": [self.u8(0x7E0800 + i) for i in range(16)],
        })
        print(f"SNAP {name}: {json.dumps(p)}", flush=True)
        return {"name": name, "label": label, "path": str(out), "probe": p}

    def center_room_ac(self, *, maiden_near_link: bool = False) -> None:
        self._pause()
        for base in (0x7E00E0, 0x7E00E2, 0x7E011E, 0x7E0120):
            self.w16(base, 0x1900)
        for base in (0x7E00E6, 0x7E00E8, 0x7E0122, 0x7E0124):
            self.w16(base, 0x1510)
        self.w8(0x7E00A9, 1)
        self.w8(0x7E00AA, 1)
        self.w8(0x7E00EE, 0)
        self.w16(0x7E0618, 0x0187); self.w16(0x7E061A, 0x0189)
        self.w16(0x7E061C, 0x017F); self.w16(0x7E061E, 0x0181)
        self.w16(ADDR["LINK_X"], 0x1978)
        self.w16(ADDR["LINK_Y"], 0x15A8)
        if maiden_near_link:
            self.set_maiden_history(0x1978, 0x15BC)

    def set_maiden_history(self, x: int, y: int) -> None:
        for i in range(20):
            self.w8(0x7E1A00 + i, y & 0xFF)
            self.w8(0x7E1A14 + i, (y >> 8) & 0xFF)
            self.w8(0x7E1A28 + i, x & 0xFF)
            self.w8(0x7E1A3C + i, (x >> 8) & 0xFF)
            self.w8(0x7E1A50 + i, 0)

    def settle_room_and_dialogue(self, room: int, max_frames: int = 900) -> None:
        for _ in range(max_frames // 4):
            mod = self.u8(ADDR["MODULE"])
            sub = self.u8(ADDR["SUB"])
            rm = self.u16(ADDR["ROOM"])
            if mod == 0x0E:
                self.tap("A", 4, 6)
                continue
            if mod == 7 and sub == 0 and rm == room and self.u8(ADDR["BRIGHT"]) == 0x0F:
                self.step(8)
                if self.u8(ADDR["MODULE"]) == 0x0E:
                    continue
                return
            self.step(4)
        raise RuntimeError(
            f"Room ${room:04X} did not settle cleanly "
            f"(mod={self.u8(ADDR['MODULE']):02X} sub={self.u8(ADDR['SUB']):02X} "
            f"room={self.u16(ADDR['ROOM']):04X} bright={self.u8(ADDR['BRIGHT']):02X} "
            f"msg_sub={self.u8(ADDR['MSG_SUB']):02X})"
        )

    def setup_d5_hero(self, follower: int = 6) -> None:
        self._pause()
        self.w8(ADDR["GAMESTATE"], 2)
        self.w8(ADDR["SPAWNPT"], 0)
        self.w8(ADDR["HP_MAX"], 0x60)
        self.w8(ADDR["HP_CUR"], 0x60)
        self.w8(ADDR["SWIM_FIRE_ROD"], 1)
        self.w8(ADDR["ICE_ROD"], 1)
        self.w8(ADDR["BOMBS"], 10)
        self.w8(ADDR["SWORD"], 3)
        self.w8(ADDR["CRYSTALS"], 0)
        self.w8(ADDR["WORLD"], 0)
        self.w8(ADDR["AC_FLAGS_HI"], 0)
        self.w8(ADDR["AD_FLAGS_HI"], 0)
        self.w8(ADDR["FOLLOWER"], follower)
        self.set_maiden_history(0x1600, 0x1C00)


def make_montage(panels: list[tuple[str, bytes]], out_path: Path, cols: int = 2) -> None:
    if not panels:
        return
    imgs = [(label, Image.open(io.BytesIO(blob)).convert("RGB")) for label, blob in panels]
    w, h = imgs[0][1].size
    bar = 22
    pad = 8
    rows = (len(imgs) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * w + (cols + 1) * pad, rows * (h + bar) + (rows + 1) * pad), (18, 22, 30))
    draw = ImageDraw.Draw(canvas)
    for idx, (label, img) in enumerate(imgs):
        r, c = divmod(idx, cols)
        x = pad + c * (w + pad)
        y = pad + r * (h + bar + pad)
        draw.rectangle([x, y, x + w - 1, y + bar - 1], fill=(32, 40, 56))
        draw.text((x + 6, y + 5), label, fill=(240, 244, 250))
        canvas.paste(img, (x, y + bar))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def run_proof(rom: Path, work: Path, artifacts_dir: Path, dry_run: bool = False,
              *, seed: Path = DEFAULT_SEED) -> dict:
    syms = sr.discover_symbols(rom, sr.sha256_file(rom))
    plan = [
        "1. Boot cold house 0x104 -> Entrance $34 ($00DB) -> Fall into $00AC (Light World Glacia)",
        "2. Maiden trigger -> Deferred Module07_15 -> Eon Abyss ($40) Volcanic + GBC Link -> Act 1 Mirage",
        "3. Act 2 Fusion ($0B) despawns Mirage -> Act 3 Twin Prisms ($02 Fire / $03 Ice) 180-deg opposition",
        "4. Boss defeat -> Crystal #5 ($04) + Exit $DB->OW $06 LW restore + Post-defeat $AC suppression",
        "5. Retry Death in $AC -> Continue lands at $00BD NE -> Walk N to $00AD -> Fall $0FC7 -> $00AC Abyss",
    ]
    if dry_run:
        return {"dry_run": True, "rom": str(rom), "artifacts_dir": str(artifacts_dir), "plan": plan}

    rt = TwinrovaProofRuntime(rom, work, artifacts_dir, syms, deadline=480.0, seed=seed)
    shots = []
    report: dict = {"rom": str(rom), "rom_sha256": sr.sha256_file(rom), "steps": {}, "screenshots": []}
    try:
        rt.boot_new_game(slot=1)
        rt.setup_d5_hero(follower=6)

        # Episode 1: Ent $34 -> $00DB -> Fall $00AD->$00AC SE Arena (Light World)
        rt.enter_entrance(0x34, 0x00DB)
        rt.settle_room_and_dialogue(0x00DB)
        require(rt.u8(ADDR["WORLD"]) == 0x00, "Fresh $00DB must be in Light World")
        rt._pause()
        rt.w16(ADDR["PREV_ROOM"], 0x00AD)
        rt.w16(ADDR["ROOM"], 0x00AC)
        rt.w8(ADDR["SUBSUB"], 0)
        rt.w8(ADDR["AC_FLAGS_HI"], 0)
        # SE quadrant coordinates/scroll from $00AD ($1B78,$1578, cam $1B00/$1510) -> $00AC SE ($1978,$1590, cam $1900/$1510)
        rt.w16(0x7E00E0, 0x1900); rt.w16(0x7E00E2, 0x1900)
        rt.w16(0x7E011E, 0x1900); rt.w16(0x7E0120, 0x1900)
        rt.w16(0x7E00E6, 0x1510); rt.w16(0x7E00E8, 0x1510)
        rt.w16(0x7E0122, 0x1510); rt.w16(0x7E0124, 0x1510)
        rt.w8(0x7E00A9, 1); rt.w8(0x7E00AA, 1)
        rt.w16(0x7E0618, 0x0187); rt.w16(0x7E061A, 0x0189)
        rt.w16(0x7E061C, 0x017F); rt.w16(0x7E061E, 0x0181)
        rt.w16(ADDR["LINK_X"], 0x1978)
        rt.w16(ADDR["LINK_Y"], 0x15A8)
        rt.set_maiden_history(0x1600, 0x1C00)
        rt.w8(ADDR["SUB"], 7)
        rt.settle_room_and_dialogue(0x00AC)
        rt.center_room_ac(maiden_near_link=True)
        rt.step(4)
        require(rt.u8(ADDR["WORLD"]) == 0x00, "Initial arrival in $00AC must remain Light World")
        require(rt.u8(ADDR["AA1"]) == 0x0B and rt.u8(ADDR["AA2"]) == 0x17 and rt.u8(ADDR["AB6"]) == 0x26,
                f"Unexpected LW Glacia WallSel header: {rt.u8(ADDR['AA1']):02X}/{rt.u8(ADDR['AA2']):02X}/{rt.u8(ADDR['AB6']):02X}")
        require(rt.u8(ADDR["SPR_STATE"]) == 0, "Twinrova must wait suppressed while Maiden follows")
        shots.append(rt.snap("twinrova_01_lw_ac", "1. $AC Light World + Maiden"))
        report["steps"]["lw_arrival"] = shots[-1]["probe"]

        # Episode 2: Maiden trigger -> Defer + Module07_15 -> Abyss $40 -> Blind_SpawnFromMaiden -> Act 1 Mirage
        rt._pause()
        rt.set_maiden_history(0x1978, 0x155C)
        rt.step(1)
        require(rt.u8(ADDR["WORLD"]) == 0x40, "Maiden trigger did not set $7EF3CA=$40")
        require(rt.u8(ADDR["SUB"]) == 0x15, f"Expected Module07_15 warp, got sub=${rt.u8(ADDR['SUB']):02X}")
        require(rt.u8(rt.sym("Twinrova_WarpPending")) == 1, "Twinrova_WarpPending must be 1 during warp")
        rt.settle_room_and_dialogue(0x00AC, max_frames=1200)
        require(rt.u8(ADDR["WORLD"]) == 0x40, "Must stay in Abyss $40 after warp")
        require(rt.u8(ADDR["AA1"]) == 0x0D and rt.u8(ADDR["AA2"]) == 0x0D and rt.u8(ADDR["AB6"]) == 0x18,
                f"Expected Abyss Profile 4 ($0D/$0D/$18), got {rt.u8(ADDR['AA1']):02X}/{rt.u8(ADDR['AA2']):02X}/{rt.u8(ADDR['AB6']):02X}")
        require(rt.u8(ADDR["MASK"]) == 0x06 and rt.u8(ADDR["LINK_GFX"]) == 0x3B,
                f"Expected GBC Link ($06/$3B), got ${rt.u8(ADDR['MASK']):02X}/${rt.u8(ADDR['LINK_GFX']):02X}")
        require(rt.u8(rt.sym("Twinrova_GfxUploaded")) == 0xCE, "Twinrova_GfxUploaded not $CE after commit")
        require(rt.u8(ADDR["SPR_STATE"]) == 9 and rt.u8(ADDR["SPR_KIND"]) == 0xCE, "Twinrova not spawned in slot 0")
        require(rt.u8(ADDR["FOLLOWER"]) == 0, "Maiden follower not dismissed")

        # Advance until Act 1 reaches Kotake ($09) -> spawns Mirror Mirage ($01)
        rt._pause()
        if rt.u8(ADDR["SPR_ACTION"]) == 8:
            rt.w8(ADDR["SPR_TIMERD"], 1)
        for _ in range(40):
            rt.step(4)
            mirage = [s for s in range(1, 16) if rt.u8(ADDR["SPR_STATE"] + s) == 9 and rt.u8(ADDR["SPR_SUBTYPE"] + s) == 1]
            if mirage:
                break
        else:
            raise AssertionError("Act 1 Mirror Mirage ($01) did not spawn")
        rt.step(16)
        shots.append(rt.snap("twinrova_02_abyss_act1_mirage", "2. Abyss $40 + Act 1 Mirage"))
        report["steps"]["abyss_act1_mirage"] = {"mirage_slots": mirage, **shots[-1]["probe"]}

        # Episode 3: Act 2 Fusion ($0B) -> Act 3 Twin Prisms ($02/$03)
        rt._pause()
        rt.w8(ADDR["SPR_HP"], 0x34)
        for _ in range(30):
            rt.step(2)
            if rt.u8(ADDR["SPR_ACTION"]) == 0x0B:
                break
        require(rt.u8(ADDR["SPR_ACTION"]) == 0x0B, "Act 2 Fusion ($0B) did not start at HP=$34")
        require(all(rt.u8(ADDR["SPR_STATE"] + s) == 0 for s in range(1, 16) if rt.u8(ADDR["SPR_KIND"] + s) == 0xCE),
                "Fusion must despawn Mirage")
        rt.step(12)
        shots.append(rt.snap("twinrova_03_abyss_fusion", "3. Act 2 Fusion Strobe ($0B)"))

        for _ in range(60):
            rt.step(4)
            if rt.u8(ADDR["SPR_MISCD"]) == 2 and rt.u8(ADDR["SPR_ACTION"]) != 0x0B:
                break
        require(rt.u8(ADDR["SPR_MISCD"]) == 2, "Did not enter Act 3 after fusion")
        rt._pause()
        rt.w8(ADDR["SPR_HP"], 0x28)
        for _ in range(25):
            rt.step(2)
            fire = [s for s in range(1, 16) if rt.u8(ADDR["SPR_STATE"] + s) == 9 and rt.u8(ADDR["SPR_SUBTYPE"] + s) == 2]
            ice = [s for s in range(1, 16) if rt.u8(ADDR["SPR_STATE"] + s) == 9 and rt.u8(ADDR["SPR_SUBTYPE"] + s) == 3]
            if fire and ice:
                break
        else:
            raise AssertionError("Act 3 Twin Elemental Prisms ($02/$03) did not spawn")
        rt.step(12)
        fs, islot = fire[0], ice[0]
        mx = rt.u8(ADDR["SPR_X_LO"]) | (rt.u8(ADDR["SPR_X_HI"]) << 8)
        my = rt.u8(ADDR["SPR_Y_LO"]) | (rt.u8(ADDR["SPR_Y_HI"]) << 8)
        fx = rt.u8(ADDR["SPR_X_LO"] + fs) | (rt.u8(ADDR["SPR_X_HI"] + fs) << 8)
        fy = rt.u8(ADDR["SPR_Y_LO"] + fs) | (rt.u8(ADDR["SPR_Y_HI"] + fs) << 8)
        ix = rt.u8(ADDR["SPR_X_LO"] + islot) | (rt.u8(ADDR["SPR_X_HI"] + islot) << 8)
        iy = rt.u8(ADDR["SPR_Y_LO"] + islot) | (rt.u8(ADDR["SPR_Y_HI"] + islot) << 8)
        require((fx + ix, fy + iy) == (mx * 2, my * 2), f"Prisms not 180-deg opposite around ({mx},{my})")
        shots.append(rt.snap("twinrova_04_abyss_act3_prisms", "4. Act 3 Twin Prisms ($02/$03)"))
        report["steps"]["act3_prisms"] = {"fire_slot": fs, "ice_slot": islot, "main": [mx, my], "fire": [fx, fy], "ice": [ix, iy]}

        # Episode 4: Native boss explosion -> Heart Container ($EA) pickup -> Crystal #5 ($04) -> Exit LW Restore
        rt._pause()
        rt.w8(ADDR["SPR_HP"], 0x00)
        for _ in range(30):
            rt.step(4)
            if rt.u8(ADDR["SPR_ACTION"]) == 0x0A:
                break
        require(rt.u8(ADDR["SPR_ACTION"]) == 0x0A, "Boss defeat did not enter Dead action $0A")
        require(all(rt.u8(ADDR["SPR_STATE"] + s) == 0 for s in range(1, 16) if rt.u8(ADDR["SPR_KIND"] + s) == 0xCE),
                "Death must despawn all Twinrova sub-sprites")
        # Wait for native $09ED9F boss explosion ($FF -> $20, ~223 frames) to spawn Heart Container ($EA)
        heart_slot = None
        for _ in range(130):
            rt.step(4)
            for s in range(16):
                if rt.u8(ADDR["SPR_STATE"] + s) != 0 and rt.u8(ADDR["SPR_KIND"] + s) == 0xEA:
                    heart_slot = s
                    break
            if heart_slot is not None:
                break
        require(heart_slot is not None, "Native boss explosion did not spawn Heart Container ($EA)")
        # Let Heart Container ($EA -> $05EF3F indoors) finish its initial bounce onto the floor
        settled_z = 0
        for _ in range(60):
            rt.step(2)
            if rt.u8(0x7E0F70 + heart_slot) == 0:
                settled_z += 1
                if settled_z >= 2:
                    break
            else:
                settled_z = 0
        # Collect Heart Container -> triggers $05EFD8 ($0403&=$80) + Crystal #5 via $01C715 Twinrova_PrizeWorldCheck
        hx = rt.u8(ADDR["SPR_X_LO"] + heart_slot) | (rt.u8(ADDR["SPR_X_HI"] + heart_slot) << 8)
        hy = rt.u8(ADDR["SPR_Y_LO"] + heart_slot) | (rt.u8(ADDR["SPR_Y_HI"] + heart_slot) << 8)
        rt._pause()
        rt.w16(ADDR["LINK_X"], hx)
        rt.w16(ADDR["LINK_Y"], hy - 4)
        for _ in range(200):
            if rt.u8(ADDR["MODULE"]) == 0x0E or rt.u8(ADDR["MSG_SUB"]) != 0:
                rt.tap("A", 4, 6)
            else:
                rt.step(4)
            if (rt.u8(ADDR["ROOM_FLAGS_HI"]) & 0x80) and rt.u8(ADDR["MODULE"]) == 7 and rt.u8(ADDR["MSG_SUB"]) == 0:
                break
        require(
            rt.u8(ADDR["ROOM_FLAGS_HI"]) & 0x80 == 0x80,
            f"Collecting Heart Container did not set $0403&$80 "
            f"(spr_state={rt.u8(ADDR['SPR_STATE']+heart_slot)} mod={rt.u8(ADDR['MODULE']):02X} "
            f"link=({rt.u16(ADDR['LINK_X']):04X},{rt.u16(ADDR['LINK_Y']):04X}) heart=({hx:04X},{hy:04X}))",
        )
        rt.settle_room_and_dialogue(0x00AC)

        # Locate Ancilla $29 (Falling Crystal #5) spawned by RoomTag_GetHeartForPrize ($01C709 -> $01C715)
        crystal_slot = None
        for _ in range(30):
            for idx in range(5):
                if rt.u8(0x7E0C4A + idx) == 0x29:
                    crystal_slot = idx
                    break
            if crystal_slot is not None:
                break
            rt.step(2)
        require(crystal_slot is not None, "RoomTag_GetHeartForPrize did not spawn Crystal #5 (Ancilla $29)")

        # Let Crystal #5 finish descending, then align Link onto its Ancilla_CheckLinkCollision ($08F72F Y=2) box
        for _ in range(70):
            rt.step(4)
            if rt.u8(0x7E0C4A + crystal_slot) != 0x29:
                break
        if rt.u8(0x7E0C4A + crystal_slot) == 0x29:
            cx = rt.u8(0x7E0C04 + crystal_slot) | (rt.u8(0x7E0C18 + crystal_slot) << 8)
            cy = rt.u8(0x7E0BFA + crystal_slot) | (rt.u8(0x7E0C0E + crystal_slot) << 8)
            rt._pause()
            rt.w16(ADDR["LINK_X"], cx + 0x14)
            rt.w16(ADDR["LINK_Y"], cy + 0x06)

        # Drive Crystal #5 ceremony -> PrepareDungeonExitFromBossFight ($00F9BF Twinrova_BossExitRestoreLW) -> OW $06
        seen_mods = []
        for _ in range(450):
            mod = rt.u8(ADDR["MODULE"])
            sub = rt.u8(ADDR["SUB"])
            if not seen_mods or seen_mods[-1] != (mod, sub):
                seen_mods.append((mod, sub))
            if mod == 0x09 and sub == 0x00 and rt.u8(ADDR["BRIGHT"]) == 0x0F:
                break
            if mod == 0x0E or rt.u8(ADDR["MSG_SUB"]) != 0:
                rt.tap("A", 3, 6)
            else:
                rt.step(8)
        require(
            rt.u8(ADDR["CRYSTALS"]) & 0x04 == 0x04,
            f"Crystal #5 pickup did not set Crystals&$04 (got ${rt.u8(ADDR['CRYSTALS']):02X}, mods={seen_mods})",
        )
        require(
            rt.u8(ADDR["MODULE"]) == 0x09 and rt.u8(0x7E008A) == 0x06,
            f"Boss crystal exit did not land on OW $06 (mod=${rt.u8(ADDR['MODULE']):02X} sub=${rt.u8(ADDR['SUB']):02X} "
            f"area=${rt.u8(0x7E008A):02X} room=${rt.u16(ADDR['ROOM']):04X} c6={rt.u8(0x7E04C6):02X} "
            f"1ce8={rt.u8(0x7E1CE8):02X} msg={rt.u16(0x7E1CF0):04X}/{rt.u8(ADDR['MSG_SUB']):02X} mods={seen_mods})",
        )
        require(rt.u8(ADDR["WORLD"]) == 0x00, f"Exiting D5 left $7EF3CA=${rt.u8(ADDR['WORLD']):02X}")
        require(rt.u8(ADDR["MASK"]) == 0x00, f"Exiting D5 left mask=${rt.u8(ADDR['MASK']):02X}")
        shots.append(rt.snap("twinrova_05_post_victory_lw", "5. Post-Victory OW $06 LW"))
        report["steps"]["victory_exit_lw"] = shots[-1]["probe"]

        # Re-enter $00AC post-defeat -> stays LW Glacia Profile 2, no Maiden/boss
        rt.enter_entrance(0x34, 0x00DB)
        rt.settle_room_and_dialogue(0x00DB)
        rt._pause()
        rt.w16(ADDR["PREV_ROOM"], 0x00DB)
        rt.w16(ADDR["ROOM"], 0x00AC)
        rt.w8(ADDR["SUBSUB"], 0)
        rt.w8(ADDR["SUB"], 7)
        rt.settle_room_and_dialogue(0x00AC)
        require(rt.u8(ADDR["WORLD"]) == 0x00, "Post-defeat $00AC must remain Light World")
        require(rt.u8(ADDR["SPR_STATE"]) == 0, "Post-defeat Twinrova must stay defeated")
        report["steps"]["post_defeat_ac"] = rt.probe(shot=True)

        # Episode 5: Retry / Death -> D5ContinueCheckpoint ($00BD NE) -> Walk N -> $00AD -> Fall $00AC Abyss
        rt._pause()
        rt.w8(ADDR["CRYSTALS"], 0x00)
        rt.enter_entrance(0x34, 0x00DB)
        rt.settle_room_and_dialogue(0x00DB)
        rt._pause()
        rt.w8(ADDR["FOLLOWER"], 0x00)
        rt.w8(ADDR["AC_FLAGS_HI"], 0x02)
        rt.w8(ADDR["AD_FLAGS_HI"], 0x00)
        rt.w16(ADDR["PREV_ROOM"], 0x00AD)
        rt.w16(ADDR["ROOM"], 0x00AC)
        rt.w8(ADDR["SUBSUB"], 0)
        rt.w16(0x7E00E0, 0x1900); rt.w16(0x7E00E2, 0x1900)
        rt.w16(0x7E00E6, 0x1510); rt.w16(0x7E00E8, 0x1510)
        rt.w8(0x7E00A9, 1); rt.w8(0x7E00AA, 1)
        rt.w16(0x7E0618, 0x0187); rt.w16(0x7E061A, 0x0189)
        rt.w16(0x7E061C, 0x017F); rt.w16(0x7E061E, 0x0181)
        rt.w16(ADDR["LINK_X"], 0x1978)
        rt.w16(ADDR["LINK_Y"], 0x15A8)
        rt.w8(ADDR["SUB"], 7)
        rt.settle_room_and_dialogue(0x00AC)
        rt.center_room_ac()
        rt.step(4)
        require(rt.u8(ADDR["WORLD"]) == 0x40, "Unbeaten retry entry to $00AC must immediately engage Abyss $40")
        require(rt.u8(ADDR["SPR_STATE"]) == 9, "Unbeaten retry must spawn Twinrova directly")

        # Die cleanly in $00AC -> GameOver ($10=$12, $11=$09) -> press Continue ($B0=0)
        # Note Twinrova_RestoreLWOnGameOver ($09F51C) runs when Continue/SaveQuit is confirmed from menu.
        rt._pause()
        hp = rt.u8(ADDR["HP_CUR"]) or 24
        rt.w8(ADDR["HP_CUR"], hp)
        rt.w8(ADDR["NOPAIN"], 0)
        rt.w8(ADDR["HURTME"], hp)
        for _ in range(240):
            rt.step(4)
            if rt.u8(ADDR["MODULE"]) == 0x12 and rt.u8(ADDR["SUB"]) == 9:
                break
        require(rt.u8(ADDR["MODULE"]) == 0x12 and rt.u8(ADDR["SUB"]) == 9,
                f"Did not reach GameOver menu ($12/$09), got ${rt.u8(ADDR['MODULE']):02X}/${rt.u8(ADDR['SUB']):02X}")

        saw_ad = False
        for _ in range(180):
            mod = rt.u8(ADDR["MODULE"])
            sub = rt.u8(ADDR["SUB"])
            if mod == 7 and sub == 0 and rt.u8(ADDR["BRIGHT"]) == 0x0F:
                break
            if mod == 0x12:
                rt.tap("A", 6, 12)
            else:
                rt.step(8)
        rt.settle_room_and_dialogue(0x00BD, max_frames=900)
        require(rt.u16(ADDR["ROOM"]) == 0x00BD, f"Continue landed in ${rt.u16(ADDR['ROOM']):04X}, expected $00BD")
        require(rt.u8(ADDR["WORLD"]) == 0x00 and rt.u8(ADDR["MASK"]) == 0x00,
                f"Continue must restore LW ($00) and normal Link ($00), got world=${rt.u8(ADDR['WORLD']):02X} mask=${rt.u8(ADDR['MASK']):02X}")
        require(0x1B00 <= rt.u16(ADDR["LINK_X"]) <= 0x1BFF and 0x1600 <= rt.u16(ADDR["LINK_Y"]) <= 0x16FF,
                f"Expected $00BD NE coords, got ({rt.u16(ADDR['LINK_X']):04X},{rt.u16(ADDR['LINK_Y']):04X})")
        require(rt.u8(ADDR["AD_FLAGS_HI"]) & 0x01 == 0x01, "$00AD bomb floor ($7EF15B&$01) not kept open")
        require(rt.u8(ADDR["SPAWNPT"]) == 0x00, "SpawnPoint $7EF3C8 stayed 0")
        shots.append(rt.snap("twinrova_06_retry_bd_checkpoint", "6. Continue -> $00BD Library NE"))
        report["steps"]["retry_bd_checkpoint"] = shots[-1]["probe"]

        # Walk Up from $00BD NE -> N 0x00 door -> $00AD -> open pit $0FC7 -> fall to $00AC Abyss!
        for _ in range(110):
            rt.step(6, "Up")
            rm = rt.u16(ADDR["ROOM"])
            if rm == 0x00AD:
                saw_ad = True
            if rm == 0x00AC and rt.u8(ADDR["MODULE"]) == 7 and rt.u8(ADDR["SUB"]) == 0:
                break
        rt.settle_room_and_dialogue(0x00AC, max_frames=900)
        require(saw_ad, "Retry walk-in did not traverse $00BD -> $00AD")
        require(rt.u16(ADDR["ROOM"]) == 0x00AC and rt.u8(ADDR["WORLD"]) == 0x40,
                f"Walk-in retry failed: room=${rt.u16(ADDR['ROOM']):04X} world=${rt.u8(ADDR['WORLD']):02X}")
        require(rt.u8(ADDR["AA1"]) == 0x0D and rt.u8(ADDR["AB6"]) == 0x18, "Retry $00AC missing Volcanic Profile 4")
        require(rt.u8(ADDR["SPR_STATE"]) == 9 and rt.u8(ADDR["SPR_KIND"]) == 0xCE, "Retry $00AC missing Twinrova")
        shots.append(rt.snap("twinrova_07_retry_ac_abyss", "7. Retry Walk-In -> $00AC Abyss"))
        report["steps"]["retry_ac_abyss"] = shots[-1]["probe"]

        # Build multi-panel visual proof montage PNGs
        montage1 = artifacts_dir / "twinrova_abyss_progression_sheet.png"
        make_montage([(s["label"], rt.captures[s["name"]]) for s in shots[:4]], montage1, cols=2)
        montage2 = artifacts_dir / "twinrova_lifecycle_retry_sheet.png"
        make_montage([(s["label"], rt.captures[s["name"]]) for s in shots[4:]], montage2, cols=3)
        report["screenshots"] = shots + [
            {"name": "twinrova_abyss_progression_sheet", "path": str(montage1)},
            {"name": "twinrova_lifecycle_retry_sheet", "path": str(montage2)},
        ]
        report["passed"] = True
        work.mkdir(parents=True, exist_ok=True)
        (work / "RESULT.json").write_text(json.dumps(report, indent=2) + "\n")
        return report
    finally:
        rt.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, default=REPO / "Roms/oos168x.sfc")
    ap.add_argument("--seed", type=Path, default=DEFAULT_SEED, help="Battery save with an existing file in slot 1")
    ap.add_argument("--work", type=Path, default=Path("/tmp/twinrova_gbc_warp_proof_work"))
    ap.add_argument("--artifacts-dir", type=Path, required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    result = run_proof(args.rom.resolve(), args.work.resolve(), args.artifacts_dir.resolve(),
                       dry_run=args.dry_run, seed=args.seed)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
