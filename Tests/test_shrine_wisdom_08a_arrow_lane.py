#!/usr/bin/env python3
"""Compiled LakeSnes check: Shrine of Wisdom room $08A middle-island arrow lane.

The middle island (rows 28-29) faces the east PegSwitch (sprite tile16 24,14 =
pixels 384,224). Island-rim objects 0x063 (37,27) and 0x064 (43,27) leave solid
cells at cols 37-38 and 45-46 on rows 28-29. Custom collision $02 on those 8
cells keeps Link out (TileBehavior_StandardCollision, usdasm bank_07 $07:D7DC)
but lets arrows through (Ancilla_TileCollisionBehaviorClass1 $08:8855 = 0).

This boots the compiled cart in full-system LakeSnes, loads showcase slot 1
(Silver Bow), enters the Shrine of Wisdom (entrance $81), loads room $08A with
Link on the island at cols 34-35 facing east, and fires one arrow:

  * the east PegSwitch toggles the peg state ($7EC172) only when the lane is open;
    the arrow crosses the $2A ledge cells at cols 39/44 (priority on, then off);
  * Link still cannot stop on the 8 cells (island walk, swim-and-hop both ways);
  * controls: the west switch (3,11) is hit by an arrow, the north Big Key door
    opens into room 0x7A, and (with a baseline cart) the loaded collision maps
    differ only in those 8 cells.

Environment:
  OOS_TEST_ROM          compiled oos168x.sfc (required for the compiled tests; they skip without it).
  OOS_08A_LANE_EXPECT   open (default) or closed. A cart built without the room 0x8A
                        custom collision fails the default; closed documents that control.
  OOS_08A_BASELINE_ROM  optional second cart: the loaded collision maps may differ only in
                        the 8 lane cells.
  OOS_08A_PROOF_DIR     optional folder for the 2x frame at the moment each switch flips.
  LAKESNES_DIR          LakeSnes source tree (defaults to ~/src/hobby/lakesnes).

Harness setup that a player does not do: showcase slot 1 SRAM, entrance $81 poke, room
load via Module07 $15, placing Link (with the camera state a real entry leaves: whole-room
limits in pair 2, follow thresholds, $AA = 0/2; see Emu._place) on the island and again at
cols 34-35 after the pots are cleared, and selecting the bow in $0202. The pot clearing,
walking, swimming and firing use controller inputs and the game's own collision.

The camera checks guard against a placement that clamps the camera (the 2026-12-14 report
of the switch hit under the bottom HUD came from a quadrant-only placement): the camera
follows Link down the island stairs, and the east switch draws above the HUD (screen y 208).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (REPO_ROOT / "Scripts" / "Build", REPO_ROOT / "Tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

ROOM = 0x008A
ENTRANCE_WISDOM = 0x81
ROOM_BX = (ROOM & 0x0F) << 9  # 0x1400
ROOM_BY = (ROOM & 0xF0) << 5  # 0x1000
LANE_CELLS = [(x, y) for y in (28, 29) for x in (37, 38, 45, 46)]
PEG_STATE = 0x7EC172
SWITCH_PX = (384, 224)  # east PegSwitch, sprite tile16 (24,14)
HUD_TOP_Y = 208  # bottom HUD (BG3 row 26) starts at screen y 208

BTN_B, BTN_Y, BTN_START, BTN_UP, BTN_DOWN, BTN_LEFT, BTN_RIGHT, BTN_A = 0, 1, 3, 4, 5, 6, 7, 8

C_HARNESS = r"""
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "snes/snes.h"
#include "snes/cpu.h"
#include "snes/cart.h"

static Snes* g = NULL;
static uint8_t rd(uint32_t a) { return snes_read(g, a); }
static void wb(uint32_t a, uint8_t v) { snes_write(g, a, v); }
static void step(int n, int mask) {
  for (int b = 0; b < 12; b++) snes_setButtonState(g, 1, b, (mask >> b) & 1);
  for (int i = 0; i < n; i++) snes_runFrame(g);
}

int main(int argc, char** argv) {
  if (argc < 2) return 2;
  FILE* f = fopen(argv[1], "rb"); if (!f) return 2;
  fseek(f, 0, SEEK_END); long n = ftell(f); fseek(f, 0, SEEK_SET);
  uint8_t* d = malloc((size_t)n);
  if (fread(d, 1, (size_t)n, f) != (size_t)n) return 2;
  fclose(f);
  g = snes_init();
  if (!snes_loadRom(g, d, (int)n)) return 2;
  free(d);
  snes_setPixelFormat(g, pixelFormatRGBX);
  snes_reset(g, true);
  printf("READY\n"); fflush(stdout);
  char line[600];
  while (fgets(line, sizeof line, stdin)) {
    char cmd[32]; if (sscanf(line, "%31s", cmd) != 1) continue;
    if (!strcmp(cmd, "QUIT")) break;
    else if (!strcmp(cmd, "SRM")) {
      char p[500]; sscanf(line, "%*s %499s", p);
      FILE* s = fopen(p, "rb"); if (!s) { printf("ERR\n"); fflush(stdout); continue; }
      fseek(s, 0, SEEK_END); long sn = ftell(s); fseek(s, 0, SEEK_SET);
      uint8_t* sd = malloc((size_t)sn); fread(sd, 1, (size_t)sn, s); fclose(s);
      snes_reset(g, true); snes_loadBattery(g, sd, (int)sn); free(sd);
      printf("OK\n");
    } else if (!strcmp(cmd, "W")) {
      unsigned a, v; sscanf(line, "%*s %x %x", &a, &v); wb(a, (uint8_t)v);
      printf("OK\n");
    } else if (!strcmp(cmd, "R")) {
      unsigned a, len = 1; sscanf(line, "%*s %x %u", &a, &len);
      printf("V ");
      for (unsigned i = 0; i < len; i++) printf("%02X", rd(a + i));
      printf("\n");
    } else if (!strcmp(cmd, "S")) {
      int fr = 1; unsigned m = 0; sscanf(line, "%*s %d %x", &fr, &m); step(fr, (int)m);
      printf("OK %u\n", g->frames);
    } else if (!strcmp(cmd, "PIX")) {
      char p[500]; sscanf(line, "%*s %499s", p);
      uint8_t* px = malloc(512 * 480 * 4); snes_setPixels(g, px);
      FILE* o = fopen(p, "wb"); fwrite(px, 1, 512 * 480 * 4, o); fclose(o); free(px);
      printf("OK\n");
    }
    fflush(stdout);
  }
  snes_free(g);
  return 0;
}
"""


def find_lakesnes() -> Path | None:
    for cand in (
        os.environ.get("LAKESNES_DIR"),
        os.environ.get("OOS_LAKESNES"),
        REPO_ROOT.parent / "lakesnes",
        REPO_ROOT.parent.parent / "lakesnes",
        Path.home() / "src" / "hobby" / "lakesnes",
    ):
        if cand and (Path(cand) / "snes" / "snes.h").is_file():
            return Path(cand)
    return None


def compile_harness(out_dir: Path, lakesnes: Path) -> Path:
    src = out_dir / "wisdom08a_harness.c"
    exe = out_dir / "wisdom08a_harness"
    src.write_text(C_HARNESS, encoding="utf-8")
    sources = [str(s) for s in sorted((lakesnes / "snes").glob("*.c"))]
    subprocess.run(["cc", "-O2", "-I", str(lakesnes), str(src), *sources, "-o", str(exe)],
                   check=True, capture_output=True)
    return exe


class Emu:
    def __init__(self, exe: Path, rom: Path):
        self.p = subprocess.Popen([str(exe), str(rom)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, bufsize=1)
        while True:  # LakeSnes prints cart info before READY
            ln = self.p.stdout.readline()
            if not ln:
                raise RuntimeError("harness exited before READY")
            if ln.strip() == "READY":
                break

    def _cmd(self, s: str) -> str:
        self.p.stdin.write(s + "\n")
        self.p.stdin.flush()
        ln = self.p.stdout.readline()
        if not ln:
            raise RuntimeError(f"harness EOF after {s!r}")
        return ln.strip()

    def srm(self, path: Path) -> None:
        assert self._cmd(f"SRM {path}") == "OK"

    def w8(self, a: int, v: int) -> None:
        self._cmd(f"W {a:X} {v & 0xFF:X}")

    def w16(self, a: int, v: int) -> None:
        self.w8(a, v)
        self.w8(a + 1, v >> 8)

    def rbytes(self, a: int, n: int) -> bytes:
        return bytes.fromhex(self._cmd(f"R {a:X} {n}")[2:])

    def r8(self, a: int) -> int:
        return self.rbytes(a, 1)[0]

    def r16(self, a: int) -> int:
        b = self.rbytes(a, 2)
        return b[0] | (b[1] << 8)

    def step(self, frames: int = 1, *buttons: int) -> None:
        mask = 0
        for b in buttons:
            mask |= 1 << b
        self._cmd(f"S {frames} {mask:X}")

    def pixels(self, raw: Path):
        from PIL import Image
        self._cmd(f"PIX {raw}")
        im = Image.frombytes("RGBA", (512, 480), raw.read_bytes()).crop((0, 16, 512, 464))
        _, b, g, r = im.split()
        return Image.merge("RGB", (r, g, b))

    def close(self) -> None:
        if self.p.poll() is None:
            self.p.stdin.write("QUIT\n")
            self.p.stdin.flush()
            self.p.wait(timeout=5)
        for pipe in (self.p.stdin, self.p.stdout, self.p.stderr):
            if pipe is not None:
                pipe.close()

    # --- game helpers -------------------------------------------------------
    def state(self) -> dict[str, int]:
        return {
            "module": self.r8(0x7E0010), "sub": self.r8(0x7E0011), "bright": self.r8(0x7E0013),
            "indoors": self.r8(0x7E001B), "room": self.r16(0x7E00A0),
            "x": self.r16(0x7E0022), "y": self.r16(0x7E0020),
        }

    def wait_playable(self, room: int | None = None, tries: int = 200) -> dict[str, int]:
        for _ in range(tries):
            s = self.state()
            if s["module"] == 0x07 and s["sub"] == 0 and s["bright"] == 0x0F and (room is None or s["room"] == room):
                return s
            self.step(4)
        raise RuntimeError(f"not playable: {self.state()}")

    def boot_slot1(self, srm: Path) -> None:
        self.srm(srm)
        for i in range(100):
            self.step(15, *( [BTN_START] if (i >= 30 and i % 2 == 0) else []))
            if self.r8(0x7E0010) != 0:
                break
        self.step(60)
        for i in range(60):
            self.step(10, *([BTN_A, BTN_START] if i % 2 == 0 else []))
            if self.r8(0x7E0010) in (7, 9):
                break
        for _ in range(40):
            self.step(5)
            if self.r8(0x7E0011) == 0 and self.r8(0x7E0013) == 0x0F:
                break
        self.step(20)

    def enter_wisdom(self) -> dict[str, int]:
        for a, v in ((0x7EF3CC, 0), (0x7EF3CA, 0), (0x7E0FFF, 0), (0x7E02B2, 0), (0x7E00BC, 0x10),
                     (0x7E010E, ENTRANCE_WISDOM), (0x7E010F, 0), (0x7E010A, 1), (0x7E04AA, 0),
                     (0x7E001B, 1), (0x7E0011, 0), (0x7E00B0, 0), (0x7E0010, 0x05)):
            self.w8(a, v)
        return self.wait_playable(room=0x00CA)

    def _place(self, lx: int, ly: int, qx: int, qy: int, facing: int) -> None:
        """Put Link at (lx, ly) in room $08A with the camera state a real entry leaves.

        A real dungeon entry (Shrine entrance into $CA) writes the quadrant limits in pair 0
        ($0600/$0604, $0608/$060C) and the whole-room limits in pair 2 ($0602/$0606 =
        top..top+$110, $060A/$060E = left..left+$100). Underworld_HandleCamera ($02:BA31)
        reads pair $A7 (vertical) and $A6 (horizontal); room $08A runs with $A6 = $A7 = 2,
        so its camera follows Link through the whole room. The follow thresholds
        $0618-$061E sit at camera + $78 (vertical) and camera + $80 (horizontal), as the
        entrance load leaves them. $AA is 0 or 2, $A9 is 0 or 1.
        """
        cx, cy = ROOM_BX + (qx << 8), ROOM_BY + (qy << 8)
        mode_x, mode_y = self.r8(0x7E00A6), self.r8(0x7E00A7)
        if mode_y == 2:
            cam_y = min(max(ROOM_BY + ly - 0x70, ROOM_BY), ROOM_BY + 0x110)
        else:
            cam_y = min(max(ROOM_BY + ly - 0x70, cy), cy + 0x10)
        cam_x = min(max(ROOM_BX + lx - 0x78, ROOM_BX), ROOM_BX + 0x100) if mode_x == 2 else cx
        self.w16(0x7E0022, ROOM_BX + lx)
        self.w16(0x7E0020, ROOM_BY + ly)
        for a, v in ((0x7E0600, cy), (0x7E0602, ROOM_BY), (0x7E0604, cy + 0x10), (0x7E0606, ROOM_BY + 0x110),
                     (0x7E0608, cx), (0x7E060A, ROOM_BX), (0x7E060C, cx), (0x7E060E, ROOM_BX + 0x100),
                     (0x7E00E0, cam_x), (0x7E00E2, cam_x), (0x7E00E6, cam_y), (0x7E00E8, cam_y),
                     (0x7E0618, (cam_y & 0x1FF) + 0x78), (0x7E061A, (cam_y & 0x1FF) + 0x7A),
                     (0x7E061C, (cam_x & 0x1FF) + 0x80), (0x7E061E, (cam_x & 0x1FF) + 0x82)):
            self.w16(a, v)
        self.w8(0x7E00A9, qx)
        self.w8(0x7E00AA, 2 * qy)
        self.w8(0x7E002F, facing)

    def camera(self) -> dict[str, int]:
        """Room-local camera (BG2 scroll) and Link position, plus the scroll modes."""
        return dict(cam_x=self.r16(0x7E00E2) - ROOM_BX, cam_y=self.r16(0x7E00E8) - ROOM_BY,
                    x=self.r16(0x7E0022) - ROOM_BX, y=self.r16(0x7E0020) - ROOM_BY,
                    mode_x=self.r8(0x7E00A6), mode_y=self.r8(0x7E00A7))

    def load_room_at(self, lx: int, ly: int, facing: int) -> dict[str, int]:
        qx, qy = int(lx >= 0x100), int(ly >= 0x100)
        self._place(lx, ly, qx, qy, facing)
        prev = self.r16(0x7E00A0)
        self.w16(0x7E00A2, prev)
        self.w16(0x7E00A0, ROOM)
        self.w8(0x7E0011, 0x15)
        self.w8(0x7E00B0, 0)
        self.wait_playable(room=ROOM)
        self._place(lx, ly, qx, qy, facing)
        self.step(2)
        return self.wait_playable(room=ROOM)

    def colmap(self, layer: int = 0) -> bytes:
        base = 0x7F2000 if layer == 0 else 0x7F3000
        return self.rbytes(base, 0x1000)


def lane_expectation() -> str:
    v = os.environ.get("OOS_08A_LANE_EXPECT", "open").strip().lower()
    if v not in ("open", "closed"):
        raise ValueError(f"OOS_08A_LANE_EXPECT must be open or closed, got {v!r}")
    return v


# Compiled $7F2000 attributes on rows 28-29, cols 36..47 (rail, rim, ledge, water, ledge, rim, rail).
LANE_ROW_OPEN = [0x02, 0x02, 0x02, 0x2A, 0x09, 0x09, 0x09, 0x09, 0x2A, 0x02, 0x02, 0x02]
LANE_ROW_CLOSED = [0x02, 0x01, 0x01, 0x2A, 0x09, 0x09, 0x09, 0x09, 0x2A, 0x01, 0x01, 0x02]
STANDARD_COLLISION_UW = {0x01, 0x02, 0x03, 0x04}  # usdasm bank_07 TileDetection_Execute_underworld
ARROW, ARROW_IN_WALL = 0x09, 0x0A


class CustomCollisionSourceTests(unittest.TestCase):
    """The tracked collision source keeps the 8 lane cells (no ROM needed)."""

    def test_room_08a_lane_cells_in_custom_collision_json(self) -> None:
        import json
        data = json.loads((REPO_ROOT / "Data" / "dungeons" / "custom_collision.json").read_text(encoding="utf-8"))
        rooms = data["rooms"] if isinstance(data, dict) else data
        entry = next((r for r in rooms if int(str(r["room_id"]), 16) == ROOM), None)
        self.assertIsNotNone(entry, "room 0x8A missing from Data/dungeons/custom_collision.json")
        tiles = {int(off): int(val) for off, val in entry["tiles"]}
        self.assertEqual(tiles, {y * 64 + x: 0x02 for x, y in LANE_CELLS})
        for x in (39, 44):  # $2A ledge cells stay vanilla
            for y in (28, 29):
                self.assertNotIn(y * 64 + x, tiles)


@unittest.skipUnless(os.environ.get("OOS_TEST_ROM"), "Set OOS_TEST_ROM to a compiled oos168x.sfc")
class ShrineWisdom08aArrowLaneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom = Path(os.environ["OOS_TEST_ROM"]).expanduser()
        if not cls.rom.is_file():
            raise FileNotFoundError(f"OOS_TEST_ROM does not exist: {cls.rom}")
        lakesnes = find_lakesnes()
        if lakesnes is None or shutil.which("cc") is None:
            raise unittest.SkipTest("LakeSnes source (LAKESNES_DIR) and cc are required")
        cls.tmp = Path(tempfile.mkdtemp(prefix="wisdom08a-"))
        cls.exe = compile_harness(cls.tmp, lakesnes)
        import generate_showcase_srm as gsrm
        cls.srm = cls.tmp / "showcase.srm"
        cls.srm.write_bytes(gsrm.build_showcase_srm())
        cls.expect = lane_expectation()
        proof = os.environ.get("OOS_08A_PROOF_DIR", "").strip()
        cls.proof_dir = Path(proof).expanduser() if proof else None
        if cls.proof_dir is not None:
            cls.proof_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _fresh(self, lx: int, ly: int, facing: int, rom: Path | None = None) -> Emu:
        e = Emu(self.exe, rom or self.rom)
        self.addCleanup(e.close)
        e.boot_slot1(self.srm)
        self.assertEqual(e.r8(0x7EF340) != 0, True, "showcase slot 1 must hold a bow")
        e.enter_wisdom()
        e.load_room_at(lx, ly, facing)
        return e

    def _clear_island_pots(self, e: Emu) -> None:
        """Lift both pots at cols 32-35 (rows 28-29) by controller and throw them west."""
        for _ in range(2):
            last = None
            for _ in range(80):
                e.step(2, BTN_RIGHT)
                x = e.r16(0x7E0022)
                if x == last:
                    break
                last = x
            e.step(2)
            e.step(2, BTN_A)
            e.step(30)
            self.assertTrue(e.r8(0x7E0308) & 0x80, "Link did not lift the island pot")
            e.step(2, BTN_LEFT)
            e.step(2)
            e.step(2, BTN_A)
            e.step(40)
            e.wait_playable(room=ROOM)
        row = e.colmap()[28 * 64:29 * 64]
        self.assertEqual(list(row[32:36]), [0, 0, 0, 0], "island pots still present")

    def _fire_and_trace(self, e: Emu, frames: int = 90, proof: str | None = None):
        e.w8(0x7E0202, 0x01)  # Y item = bow
        peg0 = e.r8(PEG_STATE)
        e.step(1, BTN_Y)
        trace = []
        hit_frame = None
        for f in range(frames):
            e.step(1)
            for i, t in enumerate(e.rbytes(0x7E0C4A, 10)):
                if t in (ARROW, ARROW_IN_WALL):
                    x = e.r8(0x7E0C04 + i) | (e.r8(0x7E0C18 + i) << 8)
                    trace.append((f, t, x - ROOM_BX, e.r8(0x7E03E4 + i), e.r8(0x7E0280 + i)))
            if hit_frame is None and e.r8(PEG_STATE) != peg0:
                hit_frame = f
                if proof and self.proof_dir is not None:
                    e.pixels(self.tmp / "f.raw").save(self.proof_dir / proof)
        return peg0, e.r8(PEG_STATE), hit_frame, trace

    def test_01_compiled_lane_attributes(self) -> None:
        e = self._fresh(0x0E8, 0xD8, 6)
        m = e.colmap()
        want = LANE_ROW_OPEN if self.expect == "open" else LANE_ROW_CLOSED
        for y in (28, 29):
            self.assertEqual([f"{v:02X}" for v in m[y * 64 + 36:y * 64 + 48]], [f"{v:02X}" for v in want],
                             f"row {y} cols 36-47")
        for x, y in LANE_CELLS:
            self.assertIn(m[y * 64 + x], STANDARD_COLLISION_UW, f"cell ({x},{y}) must stay solid for Link")

    def test_02_middle_island_arrow_hits_east_switch(self) -> None:
        e = self._fresh(0x0E8, 0xD8, 6)
        self._clear_island_pots(e)
        # Stand at cols 34-35 with the whole-room camera a player has there.
        e._place(0x110, 0xD8, 1, 0, 6)
        e.step(2, BTN_RIGHT)
        e.step(8)
        s = e.state()
        self.assertEqual((s["x"] - ROOM_BX, s["y"] - ROOM_BY), (0x110, 0xD8))
        cam = e.camera()
        self.assertLessEqual(SWITCH_PX[1] + 16 - cam["cam_y"], HUD_TOP_Y,
                             f"east switch drawn under the bottom HUD: {cam}")
        self.assertLess(SWITCH_PX[0] + 16 - cam["cam_x"], 256, f"east switch off screen: {cam}")
        peg0, peg1, hit, trace = self._fire_and_trace(e, proof="east_switch_hit.png")
        self.assertTrue(trace, "no arrow ancilla spawned")
        stuck = [t for t in trace if t[1] == ARROW_IN_WALL]
        flight = [t for t in trace if t[1] == ARROW]
        if self.expect == "open":
            self.assertIsNotNone(hit, f"east PegSwitch not hit; arrow trace tail {trace[-6:]}")
            self.assertNotEqual(peg0, peg1)
            self.assertGreaterEqual(max(t[2] for t in flight), 368, "arrow did not reach the switch column")
            self.assertTrue(any(t[3] == 0x2A and t[4] == 1 for t in flight), "arrow never crossed the col-39 ledge")
            self.assertEqual(flight[-1][4], 0, "arrow must be back on normal priority after the col-44 ledge")
        else:
            self.assertIsNone(hit, "east PegSwitch hit although the lane should be closed")
            self.assertTrue(stuck, "arrow never stopped")
            self.assertLess(stuck[0][2], 296, f"arrow should stop at the col-37 rim, got {stuck[0]}")
            self.assertEqual(stuck[0][3], 0x01)

    def test_07_island_camera_follows_link_vertically(self) -> None:
        # A real entry leaves room $08A in whole-room scroll ($A7 = 2): walking down the
        # island stairs (cols 28-29) must scroll the camera with Link, not stop at a
        # quadrant limit, and keep Link above the bottom HUD.
        e = self._fresh(0x0E0, 0xD8, 2)
        start = e.camera()
        self.assertEqual((start["mode_x"], start["mode_y"]), (2, 2), f"room $08A scroll modes {start}")
        trail = []
        for _ in range(6):
            e.step(8, BTN_DOWN)
            trail.append(e.camera())
        end = trail[-1]
        self.assertGreaterEqual(end["y"] - start["y"], 0x20, f"Link did not walk down the stairs: {trail}")
        self.assertGreaterEqual(end["cam_y"] - start["cam_y"], 0x20,
                                f"camera did not follow Link vertically: {start} -> {trail}")
        for c in trail:
            self.assertLessEqual(c["y"] + 16 - c["cam_y"], HUD_TOP_Y, f"Link under the bottom HUD: {c}")

    def test_03_link_cannot_stop_on_lane_cells(self) -> None:
        e = self._fresh(0x0E8, 0xD8, 6)
        self._clear_island_pots(e)
        e._place(0x110, 0xD8, 1, 0, 6)
        e.step(60, BTN_RIGHT)
        x_island = e.r16(0x7E0022) - ROOM_BX
        self.assertLessEqual(x_island + 15, 287, f"Link walked past the col-36 rail: x={x_island}")
        # From the water both sides, Link ledge-hops over the $2A cells and lands off the lane.
        for facing, btn, ok in ((4, BTN_LEFT, lambda x: x + 8 < 296), (6, BTN_RIGHT, lambda x: x + 8 >= 376)):
            e2 = self._fresh(0x148, 0xD8, facing)
            e2.step(60, btn)
            e2.step(30)
            x = e2.r16(0x7E0022) - ROOM_BX
            self.assertTrue(ok(x), f"swim {'west' if facing == 4 else 'east'} ended at x={x}")
            self.assertNotIn((x + 8) // 8, (37, 38, 45, 46), f"Link's centre rests on a lane cell at x={x}")

    def test_04_west_switch_arrow_unchanged(self) -> None:
        e = self._fresh(0x030, 0xE0, 0)
        e.step(2, BTN_UP)
        e.step(8)
        peg0, peg1, hit, trace = self._fire_and_trace(e, frames=70, proof="west_switch_hit.png")
        self.assertIsNotNone(hit, f"west PegSwitch (3,11) not hit; trace tail {trace[-6:]}")

    def test_05_north_big_key_door_unchanged(self) -> None:
        e = self._fresh(0x0F8, 0x40, 0)
        self.assertEqual(e.r16(0x7EF366) & 0xFFFF, 0xFFFF, "showcase slot 1 should own every Big Key")
        self.assertEqual(e.colmap()[5 * 64 + 31:5 * 64 + 33], b"\xF0\xF0", "Big Key door attribute")
        for _ in range(12):
            e.step(10, BTN_UP)
        self.assertEqual(e.r16(0x7E00A0), 0x007A, "north Big Key door should open into room 0x7A")

    @unittest.skipUnless(os.environ.get("OOS_08A_BASELINE_ROM"), "Set OOS_08A_BASELINE_ROM to diff loaded maps")
    def test_06_loaded_maps_differ_only_in_lane_cells(self) -> None:
        base = Path(os.environ["OOS_08A_BASELINE_ROM"]).expanduser()
        maps = []
        for rom in (self.rom, base):
            e = self._fresh(0x0E8, 0xD8, 6, rom=rom)
            maps.append((e.colmap(0), e.colmap(1)))
        lane = {y * 64 + x for x, y in LANE_CELLS}
        for layer in (0, 1):
            diff = {i for i in range(0x1000) if maps[0][layer][i] != maps[1][layer][i]}
            self.assertTrue(diff <= lane, f"layer {layer} differs outside the lane: {sorted(diff - lane)[:16]}")
            if layer == 1:
                self.assertEqual(diff, set())


if __name__ == "__main__":
    unittest.main()
