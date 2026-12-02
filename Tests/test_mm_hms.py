#!/usr/bin/env python3
"""Compiled 65816 + Yaze round-trip tests for MM HMS (Room $011F) & Curio Peddler ($E8) split."""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
GEN_DIR = ROOT / "Scripts" / "Generate"
for p in (str(TESTS_DIR), str(GEN_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from d4_compiled_fight_check import Cpu  # noqa: E402
import build_mm_hms_art as hms_art  # noqa: E402
import sync_yaze_editable_art as yaze_sync  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_ACTION, SPR_FRAME = 0x0D80, 0x0D90
SPR_STATE, SPR_SUBTYPE, SPR_PROPS0 = 0x0DD0, 0x0E30, 0x0E40
SPR_TYPE = 0x0E20
CAM_X, CAM_Y = 0x00E2, 0x00E8
OAM, OAM_HI = 0x0800, 0x0A20

MM_HMS_VRAM_STATE = 0x7F57C4
MM_HMS_LAST_AREA = 0x7F57C5
MM_HMS_LAST_IND = 0x7F57C6
MM_HMS_PAL_SYNCED = 0x7F57C7
HYLIAN_VRAM_STATE = 0x7F57D8
WAYWARD_VRAM_STATE = 0x7F57EA
WAYWARD_VRAM_PACK = 0x7F57F1
DB_VRAM_STATE = 0x7F57F2

PALB_SPR4A, PAL_SPR4A = 0x7EC480, 0x7EC680
PALB_SPR5A, PAL_SPR5A = 0x7EC4A0, 0x7EC6A0
PALB_SPR6A, PAL_SPR6A = 0x7EC4C0, 0x7EC6C0
PALB_SPR7A, PAL_SPR7A = 0x7EC4E0, 0x7EC6E0

SRAM_TRADING_STEP = 0x7EF43D
WRAM_TRADE_CHR_CACHE = 0x7EC87C
SRAM_FLUTE_FLAG = 0x7EF34C
SRAM_BUNNY_HOOD = 0x7EF348
SRAM_STONE_MASK = 0x7EF352
SRAM_SIDEQUEST = 0x7EF3D7
SRAM_SIDEQUEST2 = 0x7EF3D8


def find_lakesnes() -> Path | None:
    env = os.environ.get("OOS_LAKESNES") if "os" in globals() else None
    for cand in (
        *( [Path(env)] if env else [] ),
        ROOT.parent / "lakesnes",
        ROOT.parent.parent / "lakesnes",
        Path("/Users/scawful/src/hobby/lakesnes"),
    ):
        if (cand / "snes" / "cpu.c").is_file():
            return cand
    return None


def find_asar() -> str | None:
    found = shutil.which("asar") or shutil.which("z3asm")
    if found:
        return found
    fb = Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")
    return str(fb) if fb.is_file() else None


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def parse_sym(sym_path: Path) -> tuple[dict[str, int], dict[str, list[int]]]:
    labels: dict[str, int] = {}
    bank_map: dict[str, list[int]] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            bank = int(m.group(1), 16)
            addr = (bank << 16) | int(m.group(2), 16)
            name = m.group(3)
            labels[name] = addr
            bank_map.setdefault(name, []).append(bank)
    return labels, bank_map


_LIB = None
_TMP = None


def lakesnes_lib():
    global _LIB, _TMP
    if _LIB is not None:
        return _LIB
    src = find_lakesnes()
    if src is None:
        return None
    _TMP = tempfile.TemporaryDirectory(prefix="oos-mm-hms-lakesnes-")
    so = Path(_TMP.name) / "libcpu.dylib"
    subprocess.run(
        ["cc", "-shared", "-fPIC", "-O2",
         str(src / "snes" / "cpu.c"), str(src / "snes" / "statehandler.c"),
         "-o", str(so)],
        check=True,
    )
    lib = C.CDLL(str(so))
    lib.cpu_init.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]
    lib.cpu_init.restype = C.POINTER(Cpu)
    lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
    lib.cpu_runOpcode.restype = C.c_int
    _LIB = lib
    return lib


def make_harness_asm() -> str:
    return r"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_ITEMS = 0
!DISABLE_SPRITES = 0
!OOS_UNITTEST_HYLIAN_GUARD = 1
!SPECIAL_OVERWORLD_NATIVE = 0
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"
; wayward_villager.asm ChurchCast_Draw deps (Core/ram.asm, shrine_caretaker.asm), as in test_goron_villager_cast
INDOORS     = $1B
ROOM        = $A0
ROOMH       = $A1
ChurchCast_Gfx = $008000
PALB_SPR5A  = $7EC4A0 ; hylian_guard.asm palette base (Core/ram.asm)

; Minimal vanilla JumpTableLocal at $008781 (no Bank $2C guard needed)
org $008781
  db $84,$03,$7A,$84,$00,$C2,$30,$29,$FF,$00,$0A,$A8,$68,$85,$01,$C8,$B7,$00,$85,$00,$E2,$30,$A4,$03,$DC,$00,$00

; Stub external vanilla targets intercepted by Python LakeSnes Harness
Sprite_CheckActive = $30FE00
Link_ReceiveItem = $0791B3
Sprite_InvertSpeed_XY = $30FE70
Sprite_BounceFromTileCollision = $30FE74
SpriteDraw_RaceGameLady = $30FE04
HouseVillager_Main = $30FE08
Sprite_SetupHitBox = $30FE0C
Sprite_SetupHitBox_Alt = $30FE10
Link_SetupHitBox = $30FE14
DragPlayer = $30FE18
HandleIndoorCameraAndDoors = $30FE1C
Link_CancelDash = $30FE20
Sprite_Move = $30FE24
RanchGirl_SellMilk_Long = $30FE28
LoadDayNightPaletteEffect = $30FE2C
PAL_SPR5A = $7EC6A0
LinkSomaria = $02E4
POSZ = $24
POSZH = $25
org $1AF954
  RTS

org $2DFE00
Menu_Equipment_CountLow:
  db $8B,$8D,$8F,$91,$93,$95
Menu_Equipment_SupplyNames:
  fillbyte $20 : fill 84
Menu_Quest_Number3_Long:
  RTL
MenuMap_DrawTopFooter_Long:
  RTL

org $308000
incsrc "Core/sprite_new_table.asm"
incsrc "Sprites/NPCs/mask_salesman.asm"
incsrc "Sprites/NPCs/wayward_villager.asm"
incsrc "Sprites/Enemies/hylian_guard.asm"

org $328000
incsrc "Sprites/Enemies/deku_baba.asm"

org $2B8000
incsrc "Items/trading_quest.asm"
"""


def build_test_rom() -> tuple[bytes, dict[str, int], dict[str, list[int]], str]:
    asar = find_asar()
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-mm-hms-test-") as td_str:
        td = Path(td_str)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(make_harness_asm(), encoding="utf-8")
        buf = bytearray(0x400000)
        # Seed pre-patch vanilla $0DB080+$3D/$44/$48/$4B bytes required by asserts
        buf[lorom_pc(0x0DB080 + 0x3D)] = 0x82
        buf[lorom_pc(0x05CCD8)] = 0xA0
        buf[lorom_pc(0x05CCD9)] = 0x0C
        buf[lorom_pc(0x05CCDA)] = 0x20
        buf[lorom_pc(0x05CCDB)] = 0x60
        buf[lorom_pc(0x05CCDC)] = 0xB1
        buf[lorom_pc(0x05D195)] = 0xA0
        buf[lorom_pc(0x05D196)] = 0x0C
        buf[lorom_pc(0x05D197)] = 0x20
        buf[lorom_pc(0x05D198)] = 0x60
        buf[lorom_pc(0x05D199)] = 0xB1
        buf[lorom_pc(0x05BD81)] = 0xBD
        buf[lorom_pc(0x05BD82)] = 0xC0
        buf[lorom_pc(0x05BD83)] = 0x0D
        buf[lorom_pc(0x05BD84)] = 0x85
        buf[lorom_pc(0x05BD85)] = 0x06
        # hylian_guard.asm vanilla preimages (parry/contact JSLs, tile property lookup),
        # as in test_goron_villager_cast.
        buf[lorom_pc(0x05CBE9):lorom_pc(0x05CBED)] = bytes([0x22, 0x5E, 0xEB, 0x06])
        buf[lorom_pc(0x05CC6E):lorom_pc(0x05CC72)] = bytes([0x22, 0x5E, 0xEB, 0x06])
        buf[lorom_pc(0x05CBF6):lorom_pc(0x05CBFA)] = bytes([0x22, 0x21, 0xF1, 0x06])
        buf[lorom_pc(0x05CC7B):lorom_pc(0x05CC7F)] = bytes([0x22, 0x21, 0xF1, 0x06])
        buf[lorom_pc(0x06E812):lorom_pc(0x06E819)] = bytes([0xDA, 0xBB, 0xBF, 0xCF, 0xF6, 0x1D, 0xFA])
        rom.write_bytes(buf)
        res = subprocess.run(
            [asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
             f"--symbols-path={sym}", str(src), str(rom)],
            cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        labels, bank_map = parse_sym(sym)
        return rom.read_bytes(), labels, bank_map, res.stdout + res.stderr


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)
        self.stubs: dict[int, object] = {}
        self.io: dict[int, int] = {}
        self.dma_transfers: list[tuple[int, int, int]] = []
        self.talk_accept = False
        self.msg_log: list[int] = []
        self.received_items: list[int] = []
        self.oam_allocated = 0
        self.shadow_calls = 0
        self.solid_calls = 0
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()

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
        if addr in self.stubs:
            return 0x6B
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        lo = addr & 0xFFFF
        if lo in self.io:
            return self.io[lo]
        if addr & 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        val &= 0xFF
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val
            return
        lo = addr & 0xFFFF
        if 0x2100 <= lo <= 0x43FF:
            self.io[lo] = val
            if lo == 0x420B and (val & 0x01):
                vm = self.io.get(0x2116, 0) | (self.io.get(0x2117, 0) << 8)
                src = (self.io.get(0x4302, 0)
                       | (self.io.get(0x4303, 0) << 8)
                       | (self.io.get(0x4304, 0) << 16))
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                self.dma_transfers.append((vm, src, sz))
                dst = (vm * 2) & 0xFFFF
                for i in range(sz):
                    self.vram[(dst + i) & 0xFFFF] = self.read((src & 0xFF0000) | ((src + i) & 0xFFFF))

    def get(self, a: int) -> int:
        return self.read(a)

    def get16(self, a: int) -> int:
        return self.get(a) | (self.get(a + 1) << 8)

    def put(self, a: int, v: int) -> None:
        self.write(a, v)

    def put16(self, a: int, v: int) -> None:
        self.put(a, v & 0xFF)
        self.put(a + 1, (v >> 8) & 0xFF)

    def _install_stubs(self) -> None:
        def nop(h):
            return None

        def check_active(h):
            h.cpu.c = h.get(SPR_STATE + (h.cpu.x & 0xFF)) == 0x09

        def prep_oam(h):
            slot = h.cpu.x & 0xFF
            sx = (h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)) - h.get16(CAM_X)
            sy = (h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)) - h.get16(CAM_Y)
            sx_s = sx - 0x10000 if sx >= 0x8000 else sx
            sy_s = sy - 0x10000 if sy >= 0x8000 else sy
            if sx_s < -64 or sx_s >= 304 or sy_s < -64 or sy_s >= 272:
                h.cpu.c = True
                return
            h.cpu.c = False
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)
            h.put16(0x00, sx & 0xFFFF)
            h.put16(0x02, sy & 0xFFFF)
            for dp in (0x04, 0x05, 0x06, 0x07):
                h.put(dp, 0xAA)

        def alloc_oam(h):
            h.oam_allocated += 1

        def solid(h):
            h.solid_calls += 1

        def solicit(h):
            msg = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            if h.talk_accept:
                h.msg_log.append(msg)
                h.cpu.c = True
            else:
                h.cpu.c = False

        def uncond(h):
            msg = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            h.msg_log.append(msg)

        def recv(h):
            h.received_items.append(h.cpu.y & 0xFF)

        def shadow(h):
            h.shadow_calls += 1

        self.stubs[self.labels["Sprite_CheckActive"]] = check_active
        self.stubs[self.labels["Sprite_PrepOamCoord"]] = prep_oam
        self.stubs[self.labels["Sprite_OAM_AllocateDeferToPlayer"]] = alloc_oam
        self.stubs[0x06DC54] = shadow  # Sprite_DrawShadow if defined as addr
        if "Sprite_DrawShadow" in self.labels:
            self.stubs[self.labels["Sprite_DrawShadow"]] = shadow
        self.stubs[self.labels["Sprite_PlayerCantPassThrough"]] = solid
        self.stubs[self.labels["Sprite_ShowSolicitedMessageIfPlayerFacing"]] = solicit
        self.stubs[self.labels["Sprite_ShowMessageUnconditional"]] = uncond
        self.stubs[self.labels["Link_ReceiveItem"]] = recv
        self.stubs[0x0DBB67] = nop

    def call_jsl(self, target: int, *, a: int = 0, x: int = 0, y: int = 0,
                 mf: bool = True, xf: bool = True, dbr: int = 0x00, max_steps: int = 80000) -> None:
        self.ram[0x1FFF] = 0x00
        self.ram[0x1FFE] = 0xFF
        self.ram[0x1FFD] = 0xFE
        self.cpu.sp = 0x1FFC
        self.cpu.k = (target >> 16) & 0xFF
        self.cpu.pc = target & 0xFFFF
        self.cpu.dp = 0
        self.cpu.db = dbr
        self.cpu.a = a
        self.cpu.x = x
        self.cpu.y = y
        self.cpu.e = False
        self.cpu.mf = mf
        self.cpu.xf = xf
        self.cpu.c = self.cpu.z = self.cpu.v = self.cpu.n = False
        for _ in range(max_steps):
            pc24 = (self.cpu.k << 16) | self.cpu.pc
            if pc24 == 0x00FFFF:
                return
            if pc24 in self.stubs:
                self.stubs[pc24](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Execution did not return from {target:#08x}")

    def read_oam(self, count: int) -> list[tuple[int, int, int, int, int]]:
        out = []
        for i in range(count):
            b = OAM + i * 4
            out.append((self.get(b), self.get(b + 1), self.get(b + 2), self.get(b + 3), self.get(OAM_HI + i)))
        return out


class TestMmHmsAndPeddlerSplit(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels, cls.bank_map, cls.asm_log = build_test_rom()
        cls.lib = lakesnes_lib()
        if cls.lib is None:
            raise AssertionError("LakeSnes required for compiled CPU tests")

    def new_harness(self) -> Harness:
        return Harness(self.lib, self.rom, self.labels)

    def test_01_yaze_editable_manifest_and_palette_roundtrip(self) -> None:
        manifest = yaze_sync.load_manifest()
        entry = yaze_sync.get_asset_entry("mm_hms", manifest)
        self.assertEqual(entry["category"], "npcs")
        self.assertTrue(entry["palette_spec"]["editable_palette"])
        self.assertEqual(entry["compiled_extra"], ["Data/graphics/npcs/mm_hms_palette.bin"])
        self.assertEqual(entry["tile_layout"]["kind"], "custom_script")
        self.assertEqual(entry["tile_layout"]["module"], "build_mm_hms_art")

        res_check = subprocess.run(
            [sys.executable, str(GEN_DIR / "sync_yaze_editable_art.py"), "--check", "--id", "mm_hms"],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        self.assertEqual(res_check.returncode, 0, res_check.stdout + res_check.stderr)

        with tempfile.TemporaryDirectory(prefix="oos-mm-hms-yaze-") as td:
            stage = Path(td)
            for rel in (
                entry["compiled_4bpp"],
                *entry["compiled_extra"],
                entry["editable_png"],
                entry["yaze_4bpp_bin"],
                entry["yaze_pal"],
            ):
                dst = stage / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / rel, dst)

            # 1) Edit 1 pixel in Yaze 4BPP .bin -> --import --from-yaze-4bpp syncs .4bpp + PNG
            y4_path = stage / entry["yaze_4bpp_bin"]
            grid = kit.decode_yaze_4bpp_sheet(y4_path.read_bytes(), expected_height=32)
            grid[4][98] = 9  # paint 1px inside spare tile slot
            y4_path.write_bytes(kit.encode_yaze_4bpp_sheet(grid))
            res_bin = subprocess.run(
                [sys.executable, str(GEN_DIR / "sync_yaze_editable_art.py"),
                 "--root", str(stage), "--import", "mm_hms", "--from-yaze-4bpp"],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(res_bin.returncode, 0, res_bin.stdout + res_bin.stderr)
            self.assertEqual((stage / entry["compiled_4bpp"]).read_bytes(), y4_path.read_bytes())
            ok, msg = yaze_sync.check_asset(entry, root=stage)
            self.assertTrue(ok, msg)

            # 2) Edit .pal color C9 -> --import --from-yaze-4bpp rebuilds 30B mm_hms_palette.bin & PNG strip!
            ypal_path = stage / entry["yaze_pal"]
            words = list(hms_art.read_palette_file(ypal_path))
            words[9] = 0x7E1F  # distinct bright magenta BGR555 edit
            ypal_path.write_bytes(kit.encode_bgr555_pal(words))
            ok_before, _ = yaze_sync.check_asset(entry, root=stage)
            self.assertFalse(ok_before, "check_asset must detect edited .pal before --import")
            res_pal = subprocess.run(
                [sys.executable, str(GEN_DIR / "sync_yaze_editable_art.py"),
                 "--root", str(stage), "--import", "mm_hms", "--from-yaze-4bpp"],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(res_pal.returncode, 0, res_pal.stdout + res_pal.stderr)
            self.assertEqual((stage / "Data/graphics/npcs/mm_hms_palette.bin").read_bytes(),
                             struct.pack("<15H", *words[1:16]))
            ok_after, msg_after = yaze_sync.check_asset(entry, root=stage)
            self.assertTrue(ok_after, msg_after)

            # 3) Edit PNG pixel + RGBA bottom swatch strip color -> --import --from-png rebuilds .4bpp + .bin + .pal!
            png_path = stage / entry["editable_png"]
            with Image.open(png_path) as im:
                rgba = im.convert("RGBA")
            old_c14 = rgba.getpixel((14 * 8 + 4, 36))
            new_col = (24, 240, 200, 255)  # BGR555=0x67C3 on C14
            for yy in range(40):
                for xx in range(128):
                    if rgba.getpixel((xx, yy)) == old_c14:
                        rgba.putpixel((xx, yy), new_col)
            rgba.putpixel((100, 10), new_col)
            edited_png = stage / "edited_rgba.png"
            rgba.save(edited_png)
            res_png = subprocess.run(
                [sys.executable, str(GEN_DIR / "sync_yaze_editable_art.py"),
                 "--root", str(stage), "--import", "mm_hms", "--from-png", str(edited_png)],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(res_png.returncode, 0, res_png.stdout + res_png.stderr)
            ok_png, msg_png = yaze_sync.check_asset(entry, root=stage)
            self.assertTrue(ok_png, msg_png)
            rebuilt_pal = hms_art.read_palette_file(stage / "Data/graphics/npcs/mm_hms_palette.bin")
            self.assertEqual(rebuilt_pal[14], kit.rgb_to_bgr555(24, 240, 200))

    def test_02_bank66_placement_wram_safety_and_hygiene(self) -> None:
        self.assertGreaterEqual(self.labels["MmHms_Bank66Start"], 0x66C000)
        self.assertLessEqual(self.labels["MmHms_Bank66End"], 0x670000)
        self.assertLessEqual(self.labels["TradingQuest_BankEnd"], 0x66C000)

        for sym, banks in self.bank_map.items():
            if sym.startswith("MmHms_"):
                if sym in ("MmHms_VramState", "MmHms_LastArea", "MmHms_LastInd", "MmHms_PalSynced"):
                    self.assertEqual(banks, [0x7F])
                else:
                    self.assertEqual(banks, [0x66], f"{sym} escaped Bank $66: {banks}")

        # WRAM clears sibling lanes ($7F57B1..$7F57C3) and HylianGuard ($7F57D8+)
        self.assertEqual(self.labels["MmHms_VramState"], MM_HMS_VRAM_STATE)
        self.assertEqual(self.labels["MmHms_PalSynced"], MM_HMS_PAL_SYNCED)
        self.assertGreater(MM_HMS_VRAM_STATE, 0x7F57C3)
        self.assertLess(MM_HMS_PAL_SYNCED, HYLIAN_VRAM_STATE)

        # $0DB080+$E8 has !NbrTiles = 07 + Harmless ($87)
        self.assertEqual(self.rom[lorom_pc(0x0DB080 + 0xE8)], 0x87)

        # Bank $66 slice must avoid PHK : PLB
        src_txt = (ROOT / "Sprites/NPCs/mask_salesman.asm").read_text(encoding="utf-8")
        bank66_part = src_txt.split("org $66C000", 1)[1]
        self.assertNotIn("PHK : PLB", bank66_part)

    def test_03_indoor_room11f_vram_dma_sp6_palette_oam_and_shop_state_machine(self) -> None:
        h = self.new_harness()
        slot = 2
        h.put(0x10, 0x07)  # Indoors
        h.put(0x1B, 0x01)
        h.put(0xA0, 0x1F)
        h.put(0xA1, 0x01)
        h.put16(0x0ADC, 0x1234)
        h.put(SPR_TYPE + slot, 0xE8)
        h.put(SPR_SUBTYPE + slot, 0x00)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_X + slot, 0x80)
        h.put(SPR_Y + slot, 0x90)
        h.put16(CAM_X, 0x0000)
        h.put16(CAM_Y, 0x0000)

        # Seed sentinel bytes on SP7 (Link), SP5 (Sword/Shield), and SP4 (Shop Bombs/Peddler)
        for base in (PALB_SPR4A, PAL_SPR4A, PALB_SPR5A, PAL_SPR5A, PALB_SPR7A, PAL_SPR7A):
            for i in range(32):
                h.put(base + i, (base + i) & 0xFF)

        # 1) Prep arms Slot 1 DMA & syncs 30B C1-A SP6 palette + INC $15
        h.call_jsl(self.labels["Sprite_MaskSalesman_Prep"], x=slot, dbr=0x0D)
        self.assertEqual(h.get(MM_HMS_VRAM_STATE), 0x80)
        self.assertEqual(h.get(MM_HMS_LAST_AREA), 0x1F)
        self.assertEqual(h.get(MM_HMS_LAST_IND), 0x81)
        self.assertEqual(h.get(MM_HMS_PAL_SYNCED), 0x01)
        self.assertEqual(h.get(0x15), 0x01)

        expected_pal = (ROOT / "Data/graphics/npcs/mm_hms_palette.bin").read_bytes()
        for pal_base in (PALB_SPR6A, PAL_SPR6A):
            got_pal = bytes(h.get(pal_base + 2 + i) for i in range(30))
            self.assertEqual(got_pal, expected_pal)

        # SP4, SP5, SP7 completely untouched
        for base in (PALB_SPR4A, PAL_SPR4A, PALB_SPR5A, PAL_SPR5A, PALB_SPR7A, PAL_SPR7A):
            self.assertEqual([h.get(base + i) for i in range(32)], [(base + i) & 0xFF for i in range(32)])

        # 2) While VramState != $01, Long draws 0 OAM slots (no partial-upload flash)
        h.call_jsl(self.labels["Sprite_MaskSalesman_Long"], x=slot, dbr=0x06)
        self.assertEqual(h.oam_allocated, 0)

        # 3) Stream 8 VBlank frames via DekuBaba -> HylianGuard -> WaywardNpc -> MmHms NMI chain
        h.put(DB_VRAM_STATE, 0x00)
        h.put(HYLIAN_VRAM_STATE, 0x01)
        h.put(WAYWARD_VRAM_STATE, 0x01)
        for frame in range(8):
            before = len(h.dma_transfers)
            h.call_jsl(self.labels["DekuBaba_NmiUpload"], a=0x55, x=0x1122, y=0x3344, mf=True, xf=False, dbr=0x00)
            self.assertEqual((h.cpu.a & 0xFF, h.cpu.x, h.cpu.y, h.cpu.db), (0x55, 0x1122, 0x3344, 0x00))
            fdmas = h.dma_transfers[before:]
            self.assertEqual(len(fdmas), 1)
            self.assertEqual(fdmas[0][0], 0x5400 + frame * 0x80)
            self.assertEqual(fdmas[0][2], 256)
            self.assertEqual(h.get(HYLIAN_VRAM_STATE), 0x00)
            self.assertEqual(h.get(WAYWARD_VRAM_STATE), 0x00)
            self.assertEqual(h.io.get(0x4304), 0x7E)
            self.assertEqual(h.io.get(0x4302) | (h.io.get(0x4303) << 8), 0x1234)

        self.assertEqual(h.get(MM_HMS_VRAM_STATE), 0x01)
        self.assertEqual(bytes(h.vram[0x5400 * 2 : 0x5400 * 2 + 2048]),
                         (ROOT / "Data/graphics/npcs/mm_hms.4bpp").read_bytes())

        # Frame 9 is cache-hit -> 0 DMAs
        before = len(h.dma_transfers)
        h.call_jsl(self.labels["DekuBaba_NmiUpload"], mf=True, xf=False, dbr=0x00)
        self.assertEqual(len(h.dma_transfers), before)

        # 4) Draw Frame 0 & Frame 1 -> 8 OAM entries (HMS front 0..3, Pack behind 4..7, SP6 $2D)
        for frame, hms_chrs in ((0, [0x40, 0x42, 0x60, 0x62]), (1, [0x44, 0x46, 0x64, 0x66])):
            h.oam_allocated = 0
            h.put(SPR_FRAME + slot, frame)
            h.call_jsl(self.labels["Sprite_MaskSalesman_Long"], x=slot, dbr=0x06)
            self.assertEqual(h.oam_allocated, 1)
            oam = h.read_oam(8)
            expected_chrs = hms_chrs + [0x48, 0x4A, 0x68, 0x6A]
            expected_xy = [
                (0x80 - 3, 0x90 - 16), (0x80 + 13, 0x90 - 16), (0x80 - 3, 0x90), (0x80 + 13, 0x90),
                (0x80 + 5, 0x90 - 16), (0x80 + 21, 0x90 - 16), (0x80 + 5, 0x90), (0x80 + 21, 0x90),
            ]
            for idx, (ox, oy, ch, pr, hi) in enumerate(oam):
                self.assertEqual((ox, oy), expected_xy[idx], f"F{frame} tile {idx} xy")
                self.assertEqual(ch, expected_chrs[idx], f"F{frame} tile {idx} chr")
                self.assertEqual(pr, 0x2D, "Must use conflict-free SP6 Row 14 ($2D)")
                self.assertEqual(hi, 0x02, "16x16 OAM size bit")

        # 5) Direct MmHms_Draw_Long call with DBR=$66 must still write WRAM safely
        h.oam_allocated = 0
        h.put(SPR_FRAME + slot, 0)
        h.call_jsl(self.labels["MmHms_Draw_Long"], x=slot, dbr=0x66)
        self.assertEqual(h.oam_allocated, 1)

        # 6) Mutual exclusion: WaywardNpc outdoor NMI upload clears stale MmHms_VramState
        h.put(0x10, 0x09)
        h.put(WAYWARD_VRAM_STATE, 0x80)
        h.put(WAYWARD_VRAM_PACK, 0x00)
        h.call_jsl(self.labels["WaywardNpc_NmiUpload"], mf=True, xf=False, dbr=0x00)
        self.assertEqual(h.get(MM_HMS_VRAM_STATE), 0x00)

        # 7) Existing Mask Salesman state machine ($00 -> $02 -> $03 Song of Healing) still intact
        h.put(0x10, 0x07)
        h.put(MM_HMS_VRAM_STATE, 0x01)
        h.put(SPR_ACTION + slot, 0x00)
        h.put(SRAM_FLUTE_FLAG, 0x01)  # Has Lv1 Ocarina
        h.talk_accept = True
        h.call_jsl(self.labels["Sprite_MaskSalesman_Long"], x=slot, dbr=0x06)
        self.assertEqual(h.get(SPR_ACTION + slot), 0x02)
        h.call_jsl(self.labels["Sprite_MaskSalesman_Long"], x=slot, dbr=0x06)
        self.assertEqual(h.get(SPR_ACTION + slot), 0x03)
        h.call_jsl(self.labels["Sprite_MaskSalesman_Long"], x=slot, dbr=0x06)
        self.assertEqual(h.get(SRAM_FLUTE_FLAG), 0x02)
        self.assertEqual(h.get(SRAM_SIDEQUEST2) & 0x04, 0x04)

    def test_04_curio_peddler_draw_and_yoshi_doll_step1_trigger(self) -> None:
        for in_indoors, subtype in ((0x00, 0x00), (0x01, 0x01)):
            with self.subTest(indoors=in_indoors, subtype=subtype):
                h = self.new_harness()
                slot = 1
                h.put(0x10, 0x09 if in_indoors == 0 else 0x07)
                h.put(0x1B, in_indoors)
                h.put(SPR_TYPE + slot, 0xE8)
                h.put(SPR_SUBTYPE + slot, subtype)
                h.put(SPR_STATE + slot, 0x09)
                h.put(SPR_X + slot, 0x80)
                h.put(SPR_Y + slot, 0x90)
                h.put(WAYWARD_VRAM_STATE, 0x01)
                h.put(HYLIAN_VRAM_STATE, 0x01)
                h.put(MM_HMS_VRAM_STATE, 0x00)
                for i in range(32):
                    h.put(PAL_SPR6A + i, 0xEE)

                # Prep must NOT hijack Slot 1 or SP6 for Peddler
                h.call_jsl(self.labels["Sprite_MaskSalesman_Prep"], x=slot, dbr=0x0D)
                self.assertEqual(h.get(MM_HMS_VRAM_STATE), 0x00)
                self.assertEqual(h.get(MM_HMS_PAL_SYNCED), 0x00)
                self.assertEqual(h.get(WAYWARD_VRAM_STATE), 0x01)
                self.assertEqual(h.get(HYLIAN_VRAM_STATE), 0x01)
                self.assertEqual(h.get(PAL_SPR6A + 4), 0xEE)

                # Step $00, no interaction -> existing MaskSalesman $80/$82/$84/$A0 SP4 draw; step stays 0
                h.talk_accept = False
                h.put(SRAM_TRADING_STEP, 0x00)
                h.put(WRAM_TRADE_CHR_CACHE, 0x00)
                h.call_jsl(self.labels["Sprite_MaskSalesman_Long"], x=slot, dbr=0x06)
                self.assertEqual(h.solid_calls, 1)
                self.assertEqual(h.get(SRAM_TRADING_STEP), 0x00)
                oam = h.read_oam(4)
                self.assertEqual([c for _, _, c, _, _ in oam], [0x80, 0xA0, 0x84, 0x82])
                self.assertTrue(all(pr == 0x39 for _, _, _, pr, _ in oam))

                # Step $00 + talk accept -> starts Trading Quest Step $01 (Yoshi Doll) & invalidates cache!
                h.talk_accept = True
                h.call_jsl(self.labels["Sprite_MaskSalesman_Long"], x=slot, dbr=0x06)
                self.assertEqual(h.get(SRAM_TRADING_STEP), 0x01)
                self.assertEqual(h.get(WRAM_TRADE_CHR_CACHE), 0xFF)
                self.assertEqual(h.msg_log[-1], 0x00E5)

                # Step $01 + talk accept -> stays Step $01, shows holding placeholder $00E9
                h.call_jsl(self.labels["Sprite_MaskSalesman_Long"], x=slot, dbr=0x06)
                self.assertEqual(h.get(SRAM_TRADING_STEP), 0x01)
                self.assertEqual(h.msg_log[-1], 0x00E9)

                # Step $05 + talk accept -> stays Step $05, shows post-trade placeholder $0028
                h.put(SRAM_TRADING_STEP, 0x05)
                h.call_jsl(self.labels["Sprite_MaskSalesman_Long"], x=slot, dbr=0x06)
                self.assertEqual(h.get(SRAM_TRADING_STEP), 0x05)
                self.assertEqual(h.msg_log[-1], 0x0028)


if __name__ == "__main__":
    unittest.main()
