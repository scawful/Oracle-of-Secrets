#!/usr/bin/env python3
"""LakeSNES 65816 regression tests for WaywardTravel_Tick town/ranch sprite thinning guard.

Reads all sprites placed on town/ranch Overworld areas ($00, $22, $23) across phases
0, 1, and 2 from the live ROM (read-only) via `z3ed overworld-list-sprites`, compiles
the real `Sprites/NPCs/wayward_villager.asm` into a self-contained LakeSNES 65816
harness, and verifies:

  1. Every friendly/ambient town & ranch sprite ID placed on $00/$22/$23 (including
     Cucco $0B, Village Dog $25, Village Cat $28, Epona $2D, Sweep Lady $2A, Witch $36,
     Ranch Girl $3C, Richard Lady $3D, Running Man $74, Bottle Man $75, Bean Vendor $07,
     Swiftblade $87, Apples $AC) survives `WaywardTravel_Tick` across ALL 24 hours
     (0..23) when standing right beside a live $30 Wayward traveler on $00 and $23.
  2. Area $22 (non-Wayward map) sprites — including Haunted Grove Rabbit $9F — survive
     `WaywardTravel_Tick` across all 24 hours on $22.
  3. Hostile enemies ($08 Octorok, $B1 Puffstool, $11 Keese) next to a live $30 traveler
     on $00 and $23 are still thinned, distant non-soldier enemies (>= 160 px) survive,
     and Slot-1 soldiers ($41 BlueSoldier) are thinned map-wide.
"""
from __future__ import annotations

import ctypes as C
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
from _test_rom import selected_rom  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LIVE_ROM = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
)

# ALTTP sprite WRAM arrays
SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_ACTION, SPR_FRAME, SPR_MISCA, SPR_GFX = 0x0D80, 0x0D90, 0x0DA0, 0x0DC0
SPR_STATE, SPR_TIMERA, SPR_TYPE = 0x0DD0, 0x0DF0, 0x0E20
SPR_SUBTYPE, SPR_PROPS0, SPR_MISCD, SPR_BOSS = 0x0E30, 0x0E40, 0x0E90, 0x0B6B

TIME_HOURS = 0x7EE000
GAMESTATE = 0x7EF3C5
SIDEQUEST2 = 0x7EF3D8

SPR_ID_WAYWARD = 0x30
SUB_MILK_CART = 0x00
SUB_PACK_PEDDLER = 0x02
SUB_POSTMAN = 0x03

TOWN_AREAS = (0x00, 0x22, 0x23)

# Explicit non-friendly/non-regular-sprite IDs placed on $00/$22/$23:
#   - 0x3F: PalaceGuard (Part 0 storm guard on Phase 0 only, GameState < 2)
#   - 0x41: BlueSoldier (hostile Slot-1 soldier on $22 Phase 2)
#   - 0xB1: Puffstool (hostile forest mushroom enemy on $22 Phase 1/2)
#   - 0xF3: Person'sDoor (vanilla Overworld Overlord >= $F3, not a $00..$F2 sprite)
NON_FRIENDLY_OR_OVERLORD_IDS = frozenset({0x3F, 0x41, 0xB1, 0xF3})

# Area-$22-only wildlife (Haunted Grove Rabbit $9F) has non-harmless vanilla $0E40=$01
# and is only placed on non-Wayward area $22 (WaywardTravel_AreaLut[$22] == 0).
AREA_22_ONLY_AMBIENT_IDS = frozenset({0x9F})

# Additional village ambient animals that may live dynamically or indoors/outdoors
EXTRA_TOWN_AMBIENT_IDS = frozenset({0x0B, 0x25, 0x28, 0x2D})


def find_asar() -> str | None:
    return shutil.which("z3asm") or shutil.which("asar")


def find_z3ed() -> str | None:
    env_z3ed = os.environ.get("OOS_Z3ED", "").strip()
    for cand in (
        env_z3ed or None,
        str(Path.home() / ".local/yaze/daily/current/z3ed"),
        str(Path.home() / ".local/yaze/dev/current/z3ed"),
        shutil.which("z3ed"),
        "/Users/scawful/src/hobby/yaze/build/bin/z3ed",
    ):
        if cand and Path(cand).is_file():
            return cand
    return None


def resolve_live_rom() -> Path:
    # OOS_TEST_ROM (the runner's selected ROM) wins; OOS_LIVE_ROM is kept for
    # ad-hoc runs. In release mode (OOS_TEST_ROM_REQUIRED=1) there is no fallback.
    fallbacks = []
    env_rom = os.environ.get("OOS_LIVE_ROM", "").strip()
    if env_rom:
        fallbacks.append(Path(env_rom).expanduser())
    fallback = ROOT / "Roms" / "oos168.sfc"
    rom = selected_rom(*fallbacks, DEFAULT_LIVE_ROM, fallback)
    if rom is None:
        raise FileNotFoundError(f"Live ROM not found at {DEFAULT_LIVE_ROM} or {fallback}")
    return rom


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def query_live_rom_town_sprites(rom_path: Path) -> dict[int, dict[int, list[dict]]]:
    """Read all sprites placed on OW areas ($00, $22, $23) across phases 0/1/2 directly from ROM bytes (read-only)."""
    build_dir = str(ROOT / "Scripts/Build")
    if build_dir not in sys.path:
        sys.path.insert(0, build_dir)
    import check_sprite_vram_collisions as csvc  # noqa: E402

    rom = rom_path.read_bytes()
    by_area_phase: dict[int, dict[int, list[dict]]] = {
        area: {0: [], 1: [], 2: []} for area in TOWN_AREAS
    }
    for area in TOWN_AREAS:
        for phase in (0, 1, 2):
            _sheets, sprites = csvc.read_ow_area_sprites(rom, area, phase)
            for sid, subtype, sx, sy in sprites:
                by_area_phase[area][phase].append(
                    {
                        "map_id": f"0x{area:02X}",
                        "phase": phase,
                        "sprite_id": f"0x{sid:02X}",
                        "subtype": subtype,
                        "x": sx,
                        "y": sy,
                    }
                )
    return by_area_phase


def load_oracle_sprite_properties(rom_path: Path) -> tuple[dict[int, int], dict[int, int]]:
    """Build accurate runtime ($0E40, $0B6B) sprite property tables:
    base ROM $0DB080/$0DB53F overlaid with repo ASM `%Set_Sprite_Properties` definitions."""
    rom = rom_path.read_bytes()
    props_e40: dict[int, int] = {}
    props_b6b: dict[int, int] = {}
    for sid in range(0xF3):
        props_e40[sid] = rom[lorom_pc(0x0DB080 + sid)]
        props_b6b[sid] = rom[lorom_pc(0x0DB53F + sid)]

    ids_text = (ROOT / "Sprites/sprite_registry_ids.asm").read_text(encoding="utf-8")
    sym_ids: dict[str, int] = {}
    for m in re.finditer(r"^(Sprite_\w+)\s*=\s*\$([0-9A-Fa-f]{2})\b", ids_text, re.M):
        sym_ids[m.group(1)] = int(m.group(2), 16)

    def parse_num(tok: str) -> int | None:
        tok = tok.strip().split(";", 1)[0].strip()
        if tok in sym_ids:
            return sym_ids[tok]
        if re.fullmatch(r"\$[0-9A-Fa-f]+", tok):
            return int(tok[1:], 16)
        if re.fullmatch(r"0x[0-9A-Fa-f]+", tok):
            return int(tok[2:], 16)
        if tok.isdigit():
            return int(tok, 10)
        return None

    for p in sorted((ROOT / "Sprites").rglob("*.asm")):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if "%Set_Sprite_Properties" not in txt:
            continue
        cur: dict[str, int] = {}
        for ln in txt.splitlines():
            code = ln.split(";", 1)[0].strip()
            m = re.match(r"^!(\w+)\s*=\s*(.+)$", code)
            if m:
                val = parse_num(m.group(2))
                if val is not None:
                    cur[m.group(1)] = val
            if "%Set_Sprite_Properties" in code and "SPRID" in cur:
                sid = cur["SPRID"]
                if 0 <= sid < 0xF3:
                    props_e40[sid] = (
                        ((cur.get("Harmless", 0) & 1) << 7)
                        | ((cur.get("HVelocity", 0) & 1) << 6)
                        | (cur.get("NbrTiles", 0) & 0x3F)
                    )
                    props_b6b[sid] = (
                        ((cur.get("DeflectArrow", 0) & 1) << 3)
                        | ((cur.get("Boss", 0) & 1) << 1)
                        | (cur.get("CanFall", 0) & 1)
                    )
    return props_e40, props_b6b


HARNESS_ASM = r"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_ITEMS = 0
!DISABLE_SPRITES = 0
!SPECIAL_OVERWORLD_NATIVE = 0
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

INDOORS = $1B
ROOM    = $A0
ROOMH   = $A1
POSZ    = $24
POSZH   = $25
LinkSomaria = $02E4
ChurchCast_Gfx = $6B8000

Sprite_CheckActive             = $30FE00
SpriteDraw_RaceGameLady        = $30FE04
Link_ReceiveItem               = $0791B3
HouseVillager_Main             = $30FE08
Sprite_SetupHitBox             = $30FE0C
Sprite_SetupHitBox_Alt         = $30FE10
Link_SetupHitBox               = $30FE14
DragPlayer                     = $30FE18
HandleIndoorCameraAndDoors     = $30FE1C
Link_CancelDash                = $30FE20
Sprite_Move                    = $30FE24
Sprite_InvertSpeed_XY          = $30FE28
Sprite_BounceFromTileCollision = $30FE2C
RanchGirl_SellMilk_Long        = $30FE30
Sprite_MoveHoriz               = $30FE34

org $308000
incsrc "Core/sprite_new_table.asm"
incsrc "Sprites/NPCs/wayward_villager.asm"
"""


def build_wayward_rom() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    if not asar:
        raise AssertionError("z3asm or asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-town-thinning-guard-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        buf = bytearray(0x400000)
        # Pre-patch vanilla $0DB080+$3D byte checked by wayward_villager.asm
        buf[lorom_pc(0x0DB080 + 0x3D)] = 0x82
        rom.write_bytes(buf)
        cmd = [asar]
        if Path(asar).name != "z3asm":
            cmd.append("--no-title-check")
        cmd.extend([f"-I{ROOT}", "--symbols=wla", f"--symbols-path={sym}", str(src), str(rom)])
        res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, errors="replace")
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym)


class WaywardHarness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, object] = {}
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()
        # Post-Part-0 Overworld (GameState = 2)
        self.put(GAMESTATE, 0x02)

    @staticmethod
    def ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        if (addr & 0x7FFFFF) in self.stubs:
            return 0x6B  # RTL
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        val &= 0xFF
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val

    def get(self, addr: int) -> int:
        return self.read(addr)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def place_sprite(
        self,
        slot: int,
        spr_id: int,
        x: int,
        y: int,
        *,
        props_e40: int,
        props_b6b: int = 0x00,
        subtype: int = 0x00,
        state: int = 0x09,
    ) -> None:
        self.put(SPR_STATE + slot, state)
        self.put(SPR_TYPE + slot, spr_id & 0xFF)
        self.put(SPR_SUBTYPE + slot, subtype & 0xFF)
        self.put(SPR_X + slot, x & 0xFF)
        self.put(SPR_XH + slot, (x >> 8) & 0xFF)
        self.put(SPR_Y + slot, y & 0xFF)
        self.put(SPR_YH + slot, (y >> 8) & 0xFF)
        self.put(SPR_PROPS0 + slot, props_e40 & 0xFF)
        self.put(SPR_BOSS + slot, props_b6b & 0xFF)

    def _install_stubs(self) -> None:
        def stub_spawn_dynamically(h: "WaywardHarness") -> None:
            spr_type = h.cpu.a & 0xFF
            for slot in range(15, -1, -1):
                if h.get(SPR_STATE + slot) == 0:
                    h.put(SPR_STATE + slot, 0x09)
                    h.put(SPR_TYPE + slot, spr_type)
                    h.cpu.y = (h.cpu.y & 0xFF00) | slot
                    h.cpu.n = False
                    h.cpu.z = slot == 0
                    return
            h.cpu.y = (h.cpu.y & 0xFF00) | 0xFF
            h.cpu.n = True
            h.cpu.z = False

        if "Sprite_SpawnDynamically" in self.labels:
            self.stubs[self.labels["Sprite_SpawnDynamically"] & 0x7FFFFF] = stub_spawn_dynamically

    def call_jsl(
        self,
        target: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        mf: bool = True,
        xf: bool = True,
        dbr: int = 0x00,
        limit: int = 40000,
    ) -> None:
        c = self.cpu
        c.a, c.x, c.y = a & 0xFFFF, x & 0xFFFF, y & 0xFFFF
        c.sp = 0x01F0
        c.dp = 0x0000
        c.db = dbr & 0xFF
        c.mf, c.xf, c.e, c.d, c.c = mf, xf, False, False, False
        c.k = (target >> 16) & 0xFF
        c.pc = target & 0xFFFF
        sentinel = 0x3F7000
        self.put(c.sp, (sentinel >> 16) & 0xFF)
        c.sp -= 1
        self.put(c.sp, ((sentinel - 1) >> 8) & 0xFF)
        c.sp -= 1
        self.put(c.sp, (sentinel - 1) & 0xFF)
        c.sp -= 1

        for _ in range(limit):
            cur = ((c.k << 16) | c.pc) & 0x7FFFFF
            if cur == sentinel:
                if c.sp != 0x01F0:
                    raise AssertionError(f"Stack drift at 0x{target:06X}: sp=0x{c.sp:04X}")
                return
            fn = self.stubs.get(cur)
            if fn is not None:
                fn(self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Timeout calling 0x{target:06X} (stuck at 0x{c.k:02X}:{c.pc:04X})")


class TownSpriteThinningGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.live_rom_path = resolve_live_rom()
        cls.town_sprites = query_live_rom_town_sprites(cls.live_rom_path)
        cls.props_e40, cls.props_b6b = load_oracle_sprite_properties(cls.live_rom_path)
        cls.rom, cls.labels = build_wayward_rom()
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=True)
        if cls.lib is None:
            raise unittest.SkipTest("lakesnes CPU library not found")

    def _discovered_ids_for_areas(self, areas: tuple[int, ...]) -> set[int]:
        ids: set[int] = set()
        for area in areas:
            for phase in (0, 1, 2):
                for entry in self.town_sprites[area][phase]:
                    ids.add(int(entry["sprite_id"], 16))
        return ids

    def test_01_live_rom_town_ranch_sprites_discovered(self) -> None:
        """Confirm live ROM read-only discovery finds expected town/ranch actors on $00/$22/$23."""
        all_ids = self._discovered_ids_for_areas(TOWN_AREAS)
        for area in TOWN_AREAS:
            total = sum(len(self.town_sprites[area][ph]) for ph in (0, 1, 2))
            self.assertGreater(total, 0, f"Expected placed sprites on OW area 0x{area:02X}")

        expected_friendly = {
            0x07,  # BeanVendor ($00)
            0x0B,  # Cucco / Chicken ($00/$22/$23)
            0x25,  # VillageDog ($23)
            0x2A,  # SweepLady ($00)
            0x36,  # Witch ($22)
            0x3C,  # RanchGirl / FarmBoy ($00)
            0x3D,  # RichardLady ($23)
            0x74,  # RunningMan ($00)
            0x75,  # BottleMan ($23)
            0x87,  # BladeBrother / Swiftblade ($23)
            0xAC,  # Apples ($00/$23)
        }
        missing = expected_friendly - all_ids
        self.assertEqual(missing, set(), f"Missing expected town sprites in live ROM: {sorted(hex(x) for x in missing)}")

    def test_02_all_friendly_town_sprites_survive_24h_beside_wayward_traveler(self) -> None:
        """Every friendly/ambient town sprite ID placed in $00/$22/$23 (plus Cats $28 & Epona $2D)
        survives WaywardTravel_Tick across ALL 24 hours (0..23) standing right beside a live $30
        Wayward traveler on $00 and $23 (both cured & uncured, single & multi-traveler paths)."""
        discovered = self._discovered_ids_for_areas(TOWN_AREAS)
        friendly_ids = sorted(
            (discovered - NON_FRIENDLY_OR_OVERLORD_IDS - AREA_22_ONLY_AMBIENT_IDS)
            | EXTRA_TOWN_AMBIENT_IDS
        )
        self.assertIn(0x0B, friendly_ids)
        self.assertIn(0x25, friendly_ids)
        self.assertIn(0x28, friendly_ids)
        self.assertIn(0x87, friendly_ids)

        tick = self.labels["WaywardTravel_Tick"]
        base_x, base_y = 0x0800, 0x0A00

        # Test across both $00 and $23, both SideQuestProg2 states, and all 24 hours.
        for area in (0x00, 0x23):
            for cured in (0x00, 0x01):
                h = WaywardHarness(self.lib, self.rom, self.labels)
                h.put(0x10, 0x09)
                h.put(0x11, 0x00)
                h.put(0x1B, 0x00)
                h.put(0x8A, area)
                h.put(SIDEQUEST2, cured)

                # Test sprites in batches of <= 8 slots alongside an explicit non-Anju $30 traveler
                # at (base_x, base_y), leaving slots free for scheduled travelers to spawn too.
                batch_size = 8
                for b_start in range(0, len(friendly_ids), batch_size):
                    batch = friendly_ids[b_start : b_start + batch_size]
                    for hour in range(24):
                        # Clear all 16 sprite slots each hour to exercise fresh .resync + thinning
                        for sl in range(16):
                            h.put(SPR_STATE + sl, 0x00)

                        # Place explicit non-Anju $30 Wayward traveler right beside the sprites
                        h.place_sprite(
                            0,
                            SPR_ID_WAYWARD,
                            base_x,
                            base_y,
                            props_e40=self.props_e40[SPR_ID_WAYWARD],
                            props_b6b=self.props_b6b[SPR_ID_WAYWARD],
                            subtype=SUB_PACK_PEDDLER,
                        )
                        for idx, sid in enumerate(batch, start=1):
                            h.place_sprite(
                                idx,
                                sid,
                                base_x + 16,
                                base_y,
                                props_e40=self.props_e40[sid],
                                props_b6b=self.props_b6b[sid],
                            )

                        h.put(TIME_HOURS, hour)
                        h.put(0x1A, 0x00)
                        # 1st call: triggers .resync (spawns scheduled travelers + calls ThinRoadEnemies)
                        h.call_jsl(tick, dbr=0x00)
                        # 2nd call: steady-state 16-frame periodic thinning pass ($1A & $0F == 0)
                        h.call_jsl(tick, dbr=0x00)

                        for idx, sid in enumerate(batch, start=1):
                            self.assertEqual(
                                h.get(SPR_STATE + idx),
                                0x09,
                                f"Friendly sprite 0x{sid:02X} (0E40=0x{self.props_e40[sid]:02X}) "
                                f"was thinned on OW 0x{area:02X} at hour={hour:02d} cured={cured}!",
                            )

    def test_03_area_22_sprites_including_rabbit_survive_all_24_hours_on_area_22(self) -> None:
        """All sprites placed on OW $22 (including Haunted Grove Rabbit $9F, Witch $36, Cucco $0B)
        survive WaywardTravel_Tick across all 24 hours on $22 (non-Wayward AreaLut == 0)."""
        area_22_ids = sorted(
            sid
            for sid in self._discovered_ids_for_areas((0x22,))
            if sid < 0xF3
        )
        self.assertIn(0x9F, area_22_ids)
        self.assertIn(0x36, area_22_ids)
        self.assertIn(0x0B, area_22_ids)

        tick = self.labels["WaywardTravel_Tick"]
        h = WaywardHarness(self.lib, self.rom, self.labels)
        h.put(0x10, 0x09)
        h.put(0x11, 0x00)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x22)
        h.put(SIDEQUEST2, 0x01)

        for hour in range(24):
            for sl in range(16):
                h.put(SPR_STATE + sl, 0x00)
            h.place_sprite(
                0,
                SPR_ID_WAYWARD,
                0x0500,
                0x0900,
                props_e40=self.props_e40[SPR_ID_WAYWARD],
                subtype=SUB_POSTMAN,
            )
            for idx, sid in enumerate(area_22_ids, start=1):
                h.place_sprite(
                    idx,
                    sid,
                    0x0510,
                    0x0900,
                    props_e40=self.props_e40[sid],
                    props_b6b=self.props_b6b[sid],
                )
            h.put(TIME_HOURS, hour)
            h.put(0x1A, 0x00)
            h.call_jsl(tick, dbr=0x00)
            for idx, sid in enumerate(area_22_ids, start=1):
                self.assertEqual(
                    h.get(SPR_STATE + idx),
                    0x09,
                    f"Area $22 sprite 0x{sid:02X} was unexpectedly thinned at hour={hour:02d}",
                )

    def test_04_cucco_0b_survives_midday_wayward_without_anju_single_and_multi_traveler(self) -> None:
        """Direct regression test: Cucco ($0B, non-harmless $0E40=$01) on OW $23 midday (10..17)
        with NO Anju ($06) live MUST survive both single-traveler and multi-traveler thinning."""
        tick = self.labels["WaywardTravel_Tick"]
        lut_addr = self.labels["WaywardTravel_ThinClassLut"]
        self.assertEqual(
            self.rom[lorom_pc(lut_addr + 0x0B)],
            0x02,
            "WaywardTravel_ThinClassLut[$0B] must be $02 (protected village wildlife)",
        )

        for num_travelers in (1, 2):
            for hour in range(10, 18):
                h = WaywardHarness(self.lib, self.rom, self.labels)
                h.put(0x10, 0x09)
                h.put(0x11, 0x00)
                h.put(0x1B, 0x00)
                h.put(0x8A, 0x23)
                h.put(SIDEQUEST2, 0x01)
                h.put(TIME_HOURS, hour)
                h.put(0x1A, 0x00)

                # Pre-populate live non-Anju traveler(s) right beside 3 Cuccos ($0B)
                h.place_sprite(0, SPR_ID_WAYWARD, 0x0800, 0x0A00, props_e40=0x87, subtype=SUB_MILK_CART)
                if num_travelers >= 2:
                    h.place_sprite(1, SPR_ID_WAYWARD, 0x0820, 0x0A00, props_e40=0x87, subtype=SUB_POSTMAN)
                for c_slot in (2, 3, 4):
                    h.place_sprite(
                        c_slot,
                        0x0B,
                        0x0800 + (c_slot - 2) * 16,
                        0x0A08,
                        props_e40=0x01,  # Real vanilla non-harmless Cucco $0E40
                        props_b6b=0x01,
                    )

                h.call_jsl(tick, dbr=0x00)
                h.call_jsl(tick, dbr=0x00)
                for c_slot in (2, 3, 4):
                    self.assertEqual(
                        h.get(SPR_STATE + c_slot),
                        0x09,
                        f"Cucco $0B slot {c_slot} was thinned on OW $23 hour={hour} "
                        f"with {num_travelers} non-Anju traveler(s)!",
                    )

    def test_05_hostile_enemies_beside_traveler_are_thinned_while_distant_survive(self) -> None:
        """Hostile enemies ($08 Octorok, $B1 Puffstool, $11 Keese) next to a live $30 traveler
        on $00 and $23 ARE thinned (both single- and multi-traveler paths), distant non-soldier
        enemies (>= 160 px) survive, Slot-1 soldiers ($41) thin map-wide, and friendly Cucco/Dog
        in the same frame survive."""
        tick = self.labels["WaywardTravel_Tick"]
        base_x, base_y = 0x0300, 0x0280

        for area in (0x00, 0x23):
            for num_travelers in (1, 2):
                with self.subTest(area=hex(area), num_travelers=num_travelers):
                    h = WaywardHarness(self.lib, self.rom, self.labels)
                    h.put(0x10, 0x09)
                    h.put(0x11, 0x00)
                    h.put(0x1B, 0x00)
                    h.put(0x8A, area)
                    h.put(SIDEQUEST2, 0x01)
                    # Choose hour 15 on $00 or 12 on $23; pre-sync cache if testing 1 traveler cleanly
                    h.put(TIME_HOURS, 12)
                    h.put(0x1A, 0x00)

                    # Set steady-state cache so only our explicit 1 or 2 travelers exist
                    h.put(self.labels["WaywardTravel_LastInd"], 0x80)
                    h.put(self.labels["WaywardTravel_LastArea"], area)
                    h.put(self.labels["WaywardTravel_LastHour"], 12)
                    h.put(self.labels["WaywardTravel_LastFlags"], 0x01)
                    h.put(self.labels["WaywardTravel_AnyLive"], 0x01)

                    h.place_sprite(0, SPR_ID_WAYWARD, base_x, base_y, props_e40=0x87, subtype=SUB_MILK_CART)
                    if num_travelers >= 2:
                        h.place_sprite(1, SPR_ID_WAYWARD, base_x + 32, base_y, props_e40=0x87, subtype=SUB_POSTMAN)

                    # Nearby hostile enemies (within 160 px) -> MUST be thinned
                    h.place_sprite(2, 0x08, base_x + 24, base_y + 16, props_e40=self.props_e40[0x08])  # Octorok
                    h.place_sprite(3, 0xB1, base_x - 24, base_y + 8, props_e40=self.props_e40[0xB1])   # Puffstool
                    h.place_sprite(4, 0x11, base_x + 16, base_y - 24, props_e40=self.props_e40[0x11])  # Keese

                    # Distant hostile Octorok (dx = +224 px >= $A0 from all travelers) -> MUST survive
                    h.place_sprite(5, 0x08, base_x + 256, base_y, props_e40=self.props_e40[0x08])

                    # Distant Slot-1 BlueSoldier ($41, dx = +256 px) -> MUST thin map-wide
                    h.place_sprite(6, 0x41, base_x + 256, base_y + 200, props_e40=self.props_e40[0x41])

                    # Co-located friendly Cucco ($0B) & Village Dog ($25) -> MUST survive
                    h.place_sprite(7, 0x0B, base_x + 8, base_y, props_e40=self.props_e40[0x0B])
                    h.place_sprite(8, 0x25, base_x - 8, base_y, props_e40=self.props_e40[0x25])

                    h.call_jsl(tick, dbr=0x00)

                    self.assertEqual(h.get(SPR_STATE + 2), 0x00, "Nearby $08 Octorok must be thinned")
                    self.assertEqual(h.get(SPR_STATE + 3), 0x00, "Nearby $B1 Puffstool must be thinned")
                    self.assertEqual(h.get(SPR_STATE + 4), 0x00, "Nearby $11 Keese must be thinned")
                    self.assertEqual(h.get(SPR_STATE + 5), 0x09, "Distant $08 Octorok (>=160px) must survive")
                    self.assertEqual(h.get(SPR_STATE + 6), 0x00, "Slot-1 $41 BlueSoldier must thin map-wide")
                    self.assertEqual(h.get(SPR_STATE + 7), 0x09, "Nearby $0B Cucco must survive")
                    self.assertEqual(h.get(SPR_STATE + 8), 0x09, "Nearby $25 Village Dog must survive")


if __name__ == "__main__":
    unittest.main()
