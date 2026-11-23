#!/usr/bin/env python3
"""Compiled 65816 + asset verification suite for Lane 9 (abyss-gbc-npcs).

Executes real assembled ROM bytes from Roms/oos168x.sfc under LakeSnes's 65816
CPU core, verifies LZ2 decompression bit-for-bit against all 8 runtime 3bpp packs,
exercises real Bank $00 Do3To4Low16 ($00:DFB8) + IncVramUpload ($00:DEFF),
tests all Eon Abyss ($7EF3CA == #$40) NPC & prop handlers, and verifies 100%
non-interference in Light World ($00) and Special Overworld ($80).
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
GEN_DIR = ROOT / "Scripts" / "Generate"
for _p in (TESTS_DIR, GEN_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
import lz2  # noqa: E402
import sheet_codec  # noqa: E402

ROM_PATH = ROOT / "Roms" / "oos168x.sfc"
SYM_PATH = ROOT / "Roms" / "oos168x.sym"
KIT_DIR = ROOT / "Data" / "graphics" / "editable" / "abyss_gbc_npcs"
RUNTIME_PACK_NAMES = (
    "rt_windmill_guru",
    "rt_syrup_fortune",
    "rt_fairy_fountain",
    "rt_argue_bros",
    "rt_ow_dragon_cast",
    "rt_ow_animals_cast",
    "rt_indoor_town",
    "rt_showcase_variants",
)


def parse_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    in_labels = False
    for raw in sym_path.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s == "[labels]":
            in_labels = True
            continue
        if s.startswith("["):
            in_labels = False
            continue
        if not in_labels or not s:
            continue
        parts = s.split()
        if len(parts) == 2 and ":" in parts[0]:
            b_str, o_str = parts[0].split(":", 1)
            labels[parts[1]] = (int(b_str, 16) << 16) | int(o_str, 16)
    return labels


def snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0x7F
    off = addr & 0xFFFF
    if off < 0x8000 and 0x40 <= bank <= 0x6F:
        return bank * 0x8000 + off
    return bank * 0x8000 + (off - 0x8000)


class AbyssCpuFixture:
    """Minimal LakeSnes 65816 execution harness wired to real Roms/oos168x.sfc."""

    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, str] = {}
        self.traps: dict[int, str] = {}
        self.calls: list[str] = []
        self.trap_hits: list[int] = []
        self.bad_writes: list[tuple[int, int]] = []
        self.oam_alloc_requests: list[int] = []
        self.screen = (128, 128)
        self.oam_lo_base = 0x0800
        self.oam_hi_base = 0x0A00

        self.read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(
            lambda _, a: self.read(a)
        )
        self.write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(
            lambda _, a, v: self.write(a, v)
        )
        self.idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self.read_cb, self.write_cb, self.idle_cb)
        self.cpu = self.p.contents
        for n in (
            "c",
            "z",
            "v",
            "n",
            "i",
            "d",
            "e",
            "waiting",
            "stopped",
            "irqWanted",
            "nmiWanted",
            "intWanted",
            "resetWanted",
        ):
            setattr(self.cpu, n, False)
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.dp = 0
        self.cpu.sp = 0x01FF
        self.cpu.a = 0
        self.cpu.x = 0
        self.cpu.y = 0
        self.cpu.db = 0x00

        # Wire standard sprite engine ABI stubs (ROM math/VRAM $00:DFB8 and $00:DEFF run REAL bytes!)
        self.stubs[0x06F864] = "Sprite_OAM_AllocateDeferToPlayer"
        self.stubs[0x06DC54] = "Sprite_DrawShadow"
        self.stubs[0x06E416] = "Sprite_PrepOamCoord"

    def close(self) -> None:
        self.lib.cpu_free(self.p)

    def addr(self, name: str) -> int:
        val = self.labels.get("Oracle_" + name, self.labels.get(name))
        if val is None:
            raise KeyError(f"Missing symbol: {name}")
        return val

    @staticmethod
    def ram_offset(a: int) -> int | None:
        bank = a >> 16
        lo = a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return a - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, a: int) -> int:
        if a in self.stubs:
            return 0x6B  # RTL
        off = self.ram_offset(a)
        if off is not None:
            return self.ram[off]
        if (a & 0x8000) or (0x40 <= ((a >> 16) & 0x7F) <= 0x6F):
            pc = snes_to_pc(a)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, a: int, v: int) -> None:
        off = self.ram_offset(a)
        if off is None:
            self.bad_writes.append((a, v))
            return
        self.ram[off] = v & 0xFF

    def get(self, a: int) -> int:
        return self.read(a)

    def put(self, a: int, v: int) -> None:
        self.write(a, v & 0xFF)

    def word(self, a: int, v: int) -> None:
        self.put(a, v & 0xFF)
        self.put(a + 1, (v >> 8) & 0xFF)

    def rword(self, a: int) -> int:
        return self.get(a) | (self.get(a + 1) << 8)

    def handle_stub(self, name: str) -> None:
        self.calls.append(name)
        x = self.cpu.x & 0xFFFF
        if name == "Sprite_OAM_AllocateDeferToPlayer":
            req = (self.get(0x0E40 + x) & 0x1F) + 1
            self.oam_alloc_requests.append(req)
            self.word(0x90, self.oam_lo_base)
            self.word(0x92, self.oam_hi_base)
        elif name == "Sprite_PrepOamCoord":
            self.word(0x00, self.screen[0] & 0xFFFF)
            self.word(0x02, self.screen[1] & 0xFFFF)
            self.cpu.c = False

    def call_long(
        self,
        entry: int,
        *,
        x: int = 2,
        a: int = 0,
        db: int = 0x00,
        limit: int = 80000,
        check_x: bool = True,
    ) -> int | None:
        """Invoke an RTL-returning or trap-exiting routine at `entry`.

        Returns the trap address if execution reached a registered fallthrough trap,
        or None if the routine returned normally via RTL.
        """
        self.bad_writes.clear()
        self.calls.clear()
        self.trap_hits.clear()
        cpu = self.cpu
        cpu.mf = True
        cpu.xf = True
        cpu.x = x & 0xFF
        cpu.a = a & 0xFF
        cpu.db = db & 0xFF
        cpu.k = (entry >> 16) & 0xFF
        cpu.pc = entry & 0xFFFF
        sp0 = cpu.sp
        sentinel = ((entry & 0xFF0000) | 0x7000)
        # Push 24-bit return address (sentinel - 1) matching JSL
        ret = sentinel - 1
        self.put(sp0, (ret >> 16) & 0xFF)
        self.put(sp0 - 1, (ret >> 8) & 0xFF)
        self.put(sp0 - 2, ret & 0xFF)
        cpu.sp = sp0 - 3

        for _ in range(limit):
            cur = ((cpu.k & 0xFF) << 16) | (cpu.pc & 0xFFFF)
            if cur == sentinel:
                if self.bad_writes:
                    raise AssertionError(f"Unexpected non-WRAM writes: {self.bad_writes}")
                if cpu.sp != sp0:
                    raise AssertionError(f"Stack skew on {entry:#08x}: {cpu.sp:#x} != {sp0:#x}")
                if not cpu.mf or not cpu.xf:
                    raise AssertionError(f"M/X width mismatch on {entry:#08x}: mf={cpu.mf} xf={cpu.xf}")
                if check_x and (cpu.x & 0xFF) != (x & 0xFF):
                    raise AssertionError(f"Sprite X clobbered on {entry:#08x}: {cpu.x} != {x}")
                return None
            if cur in self.traps:
                self.trap_hits.append(cur)
                if self.bad_writes:
                    raise AssertionError(f"Unexpected non-WRAM writes before trap: {self.bad_writes}")
                return cur
            if cur in self.stubs:
                self.handle_stub(self.stubs[cur])
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Instruction limit exceeded at {cpu.k:02X}:{cpu.pc:04X}")

    def call_jsr_hook(
        self,
        entry: int,
        *,
        x: int = 2,
        db: int = 0x30,
        limit: int = 60000,
    ) -> int | None:
        """Invoke an in-place JML draw hook whose routine was entered via JSR in `db`."""
        self.bad_writes.clear()
        self.calls.clear()
        self.trap_hits.clear()
        cpu = self.cpu
        cpu.mf = True
        cpu.xf = True
        cpu.x = x & 0xFF
        cpu.db = db & 0xFF
        cpu.k = (entry >> 16) & 0xFF
        cpu.pc = entry & 0xFFFF
        sp0 = cpu.sp
        sentinel = ((db & 0xFF) << 16) | 0x7000
        ret = 0x6FFF  # 16-bit RTS target inside bank `db`
        self.put(sp0, (ret >> 8) & 0xFF)
        self.put(sp0 - 1, ret & 0xFF)
        cpu.sp = sp0 - 2

        for _ in range(limit):
            cur = ((cpu.k & 0xFF) << 16) | (cpu.pc & 0xFFFF)
            if cur == sentinel:
                if self.bad_writes:
                    raise AssertionError(f"Unexpected non-WRAM writes: {self.bad_writes}")
                if cpu.sp != sp0:
                    raise AssertionError(f"RTS stack skew on {entry:#08x}: {cpu.sp:#x} != {sp0:#x}")
                if (cpu.db & 0xFF) != (db & 0xFF):
                    raise AssertionError(f"DBR skew on {entry:#08x}: {cpu.db:#04x} != {db:#04x}")
                return None
            if cur in self.traps:
                self.trap_hits.append(cur)
                return cur
            if cur in self.stubs:
                self.handle_stub(self.stubs[cur])
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Instruction limit exceeded at {cpu.k:02X}:{cpu.pc:04X}")

    def setup_sprite(
        self,
        slot: int = 2,
        *,
        world: int = 0x40,
        indoors: int = 0,
        ow_area: int = 0x57,
        room: int = 0x0C9,
        spr_x: int = 128,
        spr_y: int = 128,
        cam_x: int = 0,
        cam_y: int = 0,
        subtype: int = 0,
        frame: int = 0,
    ) -> None:
        self.put(0x7EF3CA, world)
        self.put(0x1B, indoors)
        self.put(0x8A, ow_area)
        self.word(0xA0, room)
        self.word(0xE2, cam_x)
        self.word(0xE8, cam_y)
        self.word(0x22, cam_x + 96)
        self.word(0x20, cam_y + 96)
        self.put(0x1A, frame)
        self.put(0x19, 0)
        self.put(0x0D10 + slot, spr_x & 0xFF)
        self.put(0x0D30 + slot, (spr_x >> 8) & 0xFF)
        self.put(0x0D00 + slot, spr_y & 0xFF)
        self.put(0x0D20 + slot, (spr_y >> 8) & 0xFF)
        self.put(0x0F70 + slot, 0)
        self.put(0x0E30 + slot, subtype)
        self.put(0x0E40 + slot, 0xA0)  # sentinel upper bits ($E0) + count 0

    def read_oam_slots(self, count: int) -> list[dict[str, int]]:
        slots = []
        for i in range(count):
            base = self.oam_lo_base + i * 4
            hi = self.get(self.oam_hi_base + i)
            x9 = self.get(base) | ((hi & 0x01) << 8)
            slots.append(
                {
                    "x9": x9,
                    "y": self.get(base + 1),
                    "tile": self.get(base + 2),
                    "prop": self.get(base + 3),
                    "big": (hi >> 1) & 0x01,
                    "hi": hi,
                }
            )
        return slots


class AbyssGbcNpcsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        assert ROM_PATH.exists(), f"Missing built ROM: {ROM_PATH}"
        assert SYM_PATH.exists(), f"Missing symbols: {SYM_PATH}"
        cls.rom = ROM_PATH.read_bytes()
        cls.labels = parse_symbols(SYM_PATH)
        cls.lib = load_lakesnes_lib(root=ROOT)
        assert cls.lib is not None, "LakeSnes CPU shared library unavailable"

    def new_fix(self) -> AbyssCpuFixture:
        return AbyssCpuFixture(self.lib, self.rom, self.labels)

    def test_kit_check_and_bank_isolation(self) -> None:
        res = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/build_abyss_gbc_npcs.py"), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)

        code_start = self.labels["Oracle_AbyssGbcNpc_CodeStart"]
        code_end = self.labels["Oracle_AbyssGbcNpc_CodeEnd"]
        data_start = self.labels["Oracle_AbyssGbcNpc_DataStart"]
        data_end = self.labels["Oracle_AbyssGbcNpc_DataEnd"]
        self.assertTrue(0x738000 <= code_start < code_end <= 0x73FFFF)
        self.assertTrue(0x748000 <= data_start < data_end <= 0x74FFFF)

        asm_code = "\n".join(
            ln.split(";", 1)[0]
            for ln in (ROOT / "Sprites/NPCs/abyss_gbc_npcs.asm").read_text(encoding="utf-8").splitlines()
        )
        self.assertNotIn("Slot1_ActiveOwner", asm_code)
        self.assertNotIn("Slot1Owner_", asm_code)

    def test_rom_hook_opcodes_and_resume_guards(self) -> None:
        # 1. Verify exact in-place JML hooks in Bank $30/$31/$32 and resume instructions
        def read_le(addr: int, size: int) -> int:
            pc = snes_to_pc(addr)
            return int.from_bytes(self.rom[pc : pc + size], "little")

        def jml_target(addr: int) -> int:
            pc = snes_to_pc(addr)
            self.assertEqual(self.rom[pc], 0x5C, f"Expected JML at {addr:#08x}")
            return self.rom[pc + 1] | (self.rom[pc + 2] << 8) | (self.rom[pc + 3] << 16)

        def jsl_target(addr: int) -> int:
            pc = snes_to_pc(addr)
            self.assertEqual(self.rom[pc], 0x22, f"Expected JSL at {addr:#08x}")
            return self.rom[pc + 1] | (self.rom[pc + 2] << 8) | (self.rom[pc + 3] << 16)

        self.assertEqual(jsl_target(0x05E019), self.labels["Oracle_AbyssGbcNpc_ArgueBros_Draw"])
        self.assertEqual(jml_target(0x0DD49F), self.labels["Oracle_AbyssGbcNpc_Syrup_Draw"])
        self.assertEqual(jsl_target(0x1EEF1B), self.labels["Oracle_AbyssGbcNpc_Shopkeeper_Draw"])
        self.assertEqual(jsl_target(0x1EEF94), self.labels["Oracle_AbyssGbcNpc_Shopkeeper_Draw"])
        self.assertEqual(jml_target(0x1EE2C6), self.labels["Oracle_AbyssGbcNpc_BombShop_Draw"])
        self.assertEqual(read_le(0x1EE2E4, 4), 0x06DC5422)
        self.assertEqual(jml_target(0x06B308), self.labels["Oracle_AbyssGbcNpc_Smithy_Draw"])

        self.assertEqual(jml_target(self.labels["Oracle_Sprite_EonDog_Draw"]), self.labels["Oracle_AbyssGbcNpc_Dog_DrawHook"])
        self.assertEqual(read_le(self.labels["Oracle_Sprite_EonDog_Draw"] + 6, 2), 0x6038)  # SEC : RTS

        self.assertEqual(jml_target(self.labels["Oracle_GreatFairy_DrawCore"]), self.labels["Oracle_AbyssGbcNpc_GreatFairy_DrawHook"])
        self.assertEqual(read_le(self.labels["Oracle_GreatFairy_DrawCore"] + 6, 1), 0x60)  # RTS

        self.assertEqual(jml_target(self.labels["Oracle_Sprite_WindmillGuy_Draw"]), self.labels["Oracle_AbyssGbcNpc_Windmill_DrawHook"])
        self.assertEqual(read_le(self.labels["Oracle_Sprite_WindmillGuy_Draw"] + 6, 2), 0x6038)

        self.assertEqual(jml_target(self.labels["Oracle_Sprite_DekuScrub_Draw"]), self.labels["Oracle_AbyssGbcNpc_DekuScrub_DrawHook"])
        self.assertEqual(read_le(self.labels["Oracle_Sprite_DekuScrub_Draw"] + 6, 1), 0x60)

        self.assertEqual(jml_target(self.labels["Oracle_Sprite_Vasu_Draw"]), self.labels["Oracle_AbyssGbcNpc_Vasu_DrawHook"])
        self.assertEqual(read_le(self.labels["Oracle_Sprite_Vasu_Draw_start_index"] - 1, 1), 0x60)

        hms_long = self.labels["Oracle_Sprite_MaskSalesman_Long"]
        self.assertEqual(jml_target(hms_long), self.labels["Oracle_AbyssGbcNpc_MaskSalesman_Main"])
        self.assertEqual(read_le(hms_long + 5, 1), 0xF0)  # BEQ .peddler
        self.assertEqual(read_le(hms_long + 16, 4), 0x31800022)  # JSL Sprite_CheckActive
        self.assertEqual(read_le(self.labels["Oracle_Sprite_MaskSalesman_Long_peddler"] + 3, 4), 0x31800022)

        # Bank $06 bare RTL trampoline used by PEA.w $DC5B-1 wrappers
        self.assertEqual(read_le(0x06DC5B, 1), 0x6B)

        # NewSprRoutinesLong entries ($0B, $1F, $28, $E3, $F2)
        new_tbl = self.labels["Oracle_NewSprRoutinesLong"]
        for sid, sym in (
            (0x0B, "Oracle_AbyssGbcNpc_Cucco_Main"),
            (0x1F, "Oracle_AbyssGbcNpc_SickKid_Main"),
            (0x28, "Oracle_AbyssGbcNpc_HintNpc_Main"),
            (0xE3, "Oracle_AbyssGbcNpc_SmallFairy_Main"),
            (0xF2, "Oracle_AbyssGbcNpc_Goron_Main"),
        ):
            self.assertEqual(read_le(new_tbl + sid * 3, 3), self.labels[sym])

    def test_lz2_decompression_bit_exact_all_packs(self) -> None:
        entry = self.labels["Oracle_AbyssGbcNpc_DecompressLZ2"]
        f = self.new_fix()
        try:
            for pack_id, stem in enumerate(RUNTIME_PACK_NAMES):
                txt_path = KIT_DIR / "runtime" / f"{stem}.txt"
                lz2_path = KIT_DIR / "runtime" / f"{stem}.lz2"
                expected_3bpp = sheet_codec.grid_to_sheet(
                    sheet_codec.text_to_grid(txt_path.read_text(encoding="utf-8"))
                )
                self.assertEqual(len(expected_3bpp), 0x600)
                self.assertEqual(lz2.decompress(lz2_path.read_bytes())[0], expected_3bpp)

                f.ram[0x14000:0x14600] = b"\xAA" * 0x600
                f.call_long(entry, a=pack_id, check_x=False)
                actual = bytes(f.ram[0x14000:0x14600])
                self.assertEqual(actual, expected_3bpp, f"LZ2 mismatch for pack {pack_id} ({stem})")
        finally:
            f.close()

    def test_ensure_pack_vram_staging_modes_and_palette_protection(self) -> None:
        ensure = self.labels["Oracle_AbyssGbcNpc_EnsurePack"]
        f = self.new_fix()
        try:
            # Guard sentinel colors in C0 & C8..C15 of SP5/SP6 (Sword/Shield/Gloves)
            for row_base in (0x7EC4A0, 0x7EC6A0, 0x7EC4C0, 0x7EC6C0):
                f.word(row_base, 0x1357)
                for c in range(8, 16):
                    f.word(row_base + c * 2, 0x2400 + c)

            # 1. Full mode (Pack 0 Windmill): 4 NMI uploads ($0C..$0F) -> ready on frame 5
            f.setup_sprite(2, world=0x40, indoors=1, room=0x0C9)
            f.put(0x0412, 0x10)
            steps = []
            for _ in range(5):
                f.put(0x06, 0)  # Pack 0
                f.put(0x07, 0)  # SlotFull
                f.call_long(ensure, x=2)
                steps.append((f.cpu.c, f.get(0x0412), f.get(0x19), f.rword(0x0118)))
                if f.get(0x19) != 0:
                    f.put(0x19, 0)  # NMI clears $19
            self.assertEqual([s[0] for s in steps], [False, False, False, False, True])
            self.assertEqual([s[2] for s in steps], [0x5C, 0x5D, 0x5E, 0x5F, 0x00])
            self.assertEqual([s[3] for s in steps[:4]], [0x1800, 0x1A00, 0x1C00, 0x1E00])
            # Verify SP5 C1..C7 = mistermike7, SP6 C1..C7 = windmill7, C0 & C8..C15 untouched
            self.assertEqual(f.rword(0x7EC6A2), 0x0000)
            self.assertEqual(f.rword(0x7EC6A4), 0x7FFF)
            self.assertEqual(f.rword(0x7EC6C6), 0x3213)  # windmill7 C3
            for row_base in (0x7EC4A0, 0x7EC6A0, 0x7EC4C0, 0x7EC6C0):
                self.assertEqual(f.rword(row_base), 0x1357)
                for c in range(8, 16):
                    self.assertEqual(f.rword(row_base + c * 2), 0x2400 + c)

            # 2. SlotLowOnly (Pack 4 OW $57): uploads $5C, $5D ONLY (Darknut $E0..$FF untouched!)
            f.setup_sprite(2, world=0x40, indoors=0, ow_area=0x57)
            f.put(0x0412, 0x10)
            low_steps = []
            for _ in range(3):
                f.put(0x06, 4)  # Pack 4
                f.put(0x07, 1)  # SlotLowOnly
                f.call_long(ensure, x=2)
                low_steps.append((f.cpu.c, f.get(0x0412), f.get(0x19), f.rword(0x0118)))
                if f.get(0x19) != 0:
                    f.put(0x19, 0)
            self.assertEqual([s[0] for s in low_steps], [False, False, True])
            self.assertEqual([s[2] for s in low_steps], [0x5C, 0x5D, 0x00])
            # Verify SP6 switched cleanly to dragon7 (shares C1=$0000 with windmill7, differs on C2/C3!)
            self.assertEqual(f.rword(0x7EC6C4), 0x4F9F)  # dragon7 C2
            self.assertEqual(f.rword(0x7EC6C6), 0x475F)  # dragon7 C3

            # 3. SlotHighOnly (Pack 6 Room $123): uploads $5E, $5F ONLY + preserves SP5 (PolsVoice!)
            f.word(0x7EC6A2, 0x5555)
            f.word(0x7EC6A4, 0x6666)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x123)
            f.put(0x0412, 0x10)
            hi_steps = []
            for _ in range(3):
                f.put(0x06, 6)  # Pack 6
                f.put(0x07, 2)  # SlotHighOnly
                f.call_long(ensure, x=2)
                hi_steps.append((f.cpu.c, f.get(0x0412), f.get(0x19), f.rword(0x0118)))
                if f.get(0x19) != 0:
                    f.put(0x19, 0)
            self.assertEqual([s[0] for s in hi_steps], [False, False, True])
            self.assertEqual([s[2] for s in hi_steps], [0x5E, 0x5F, 0x00])
            self.assertEqual(f.rword(0x7EC6A2), 0x5555)  # PolsVoice SP5 preserved!
            self.assertEqual(f.rword(0x7EC6A4), 0x6666)
            self.assertEqual(f.rword(0x7EC6C8), 0x6C34)  # ravio7 C4

            # 4. Co-resident Room $11F cache hit (Shopkeeper $BB + HMS $E8 share Pack 6 without thrash)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x11F)
            f.put(0x0412, 0x10)
            for _ in range(5):
                f.put(0x06, 6)
                f.put(0x07, 0)
                f.call_long(ensure, x=2)
                if f.get(0x19) != 0:
                    f.put(0x19, 0)
            self.assertTrue(f.cpu.c)
            # Second actor on slot 3 in same frame immediately hits cache -> Carry set, 0 reload!
            f.put(0x06, 6)
            f.put(0x07, 0)
            f.call_long(ensure, x=3)
            self.assertTrue(f.cpu.c)
            self.assertEqual(f.get(0x19), 0)
        finally:
            f.close()

    def _ready_ensure(self, f: AbyssCpuFixture, pack_id: int, slot_mode: int, *, indoors: int = 1, ow_area: int = 0x57, room: int = 0x0C9) -> None:
        ensure = self.labels["Oracle_AbyssGbcNpc_EnsurePack"]
        f.put(0x7EF3CA, 0x40)
        f.put(0x1B, indoors)
        f.put(0x8A, ow_area)
        f.word(0xA0, room)
        f.put(0x0412, 0x10)
        f.put(0x19, 0)
        for _ in range(6):
            f.put(0x06, pack_id)
            f.put(0x07, slot_mode)
            f.call_long(ensure, x=2)
            if f.get(0x19) != 0:
                f.put(0x19, 0)
            if f.cpu.c:
                return
        raise AssertionError(f"Failed to stage pack {pack_id}")

    def test_abyss_draw_handlers_and_oam_layouts(self) -> None:
        f = self.new_fix()
        try:
            # Windmill ($B2): 5 sprite slots + 1 trailing shadow slot = 6 allocated, $0E40,X = $A5
            self._ready_ensure(f, 0, 0, indoors=1, room=0x0C9)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x0C9, spr_x=120, spr_y=120, frame=0x08)
            f.oam_alloc_requests.clear()
            f.call_long(self.labels["Oracle_AbyssGbcNpc_Windmill_Draw"], x=2)
            self.assertEqual(f.oam_alloc_requests[-1], 6)
            self.assertEqual(f.get(0x0E40 + 2), 0xA5)  # shadow slot 5 reserved ($0E40,X & $1F == 5)
            oam = f.read_oam_slots(5)
            self.assertEqual(oam[0]["tile"], 0xCC)
            self.assertEqual([s["tile"] for s in oam[1:]], [0xC4, 0xC6, 0xE4, 0xE6])  # frame 1 sails
            self.assertEqual([s["prop"] & 0x0F for s in oam], [0x0B, 0x0D, 0x0D, 0x0D, 0x0D])

            # GreatFairy ($C8): 6 slots, Red ($C0) vs Blue ($C6) by subtype bit 0
            self._ready_ensure(f, 2, 0, indoors=1, room=0x115)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x115, subtype=1, frame=0x08)
            f.oam_alloc_requests.clear()
            f.call_long(self.labels["Oracle_AbyssGbcNpc_GreatFairy_Draw"], x=2)
            self.assertEqual(f.oam_alloc_requests[-1], 6)
            gf_oam = f.read_oam_slots(6)
            self.assertEqual([s["tile"] for s in gf_oam], [0xC9, 0xE9, 0xCB, 0xDB, 0xEB, 0xFB])
            self.assertEqual([s["big"] for s in gf_oam], [1, 1, 0, 0, 0, 0])

            # Syrup ($31): 3 slots (top, cauldron, Mushroom/Soup prop) via JML hook
            self._ready_ensure(f, 1, 0, indoors=1, room=0x122)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x122, spr_x=112, spr_y=120)
            f.traps[0x0DC782] = "bank0d_rts"
            f.oam_alloc_requests.clear()
            hit = f.call_long(self.labels["Oracle_AbyssGbcNpc_Syrup_Draw"], x=2)
            self.assertEqual(hit, 0x0DC782)
            self.assertEqual(f.oam_alloc_requests[-1], 3)
            self.assertEqual([s["tile"] for s in f.read_oam_slots(3)], [0xC0, 0xE0, 0xCA])

            # ArgueBros ($32): $0F4 Ingo + Megaphone ($C2,$CE) vs $0F5 Dr.Left ($C8,$E8)
            self._ready_ensure(f, 3, 0, indoors=1, room=0x0F4)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x0F4)
            f.call_long(self.labels["Oracle_AbyssGbcNpc_ArgueBros_Draw"], x=2)
            self.assertEqual([s["tile"] for s in f.read_oam_slots(2)], [0xC2, 0xCE])
            self._ready_ensure(f, 3, 0, indoors=1, room=0x0F5)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x0F5)
            f.call_long(self.labels["Oracle_AbyssGbcNpc_ArgueBros_Draw"], x=2)
            self.assertEqual([s["tile"] for s in f.read_oam_slots(2)], [0xC8, 0xE8])

            # Shopkeeper ($BB) in Room $123 -> Ravio + Majora's Mask ($E0,$EA) with SlotHighOnly
            self._ready_ensure(f, 6, 2, indoors=1, room=0x123)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x123)
            f.call_long(self.labels["Oracle_AbyssGbcNpc_Shopkeeper_Draw"], x=2)
            self.assertEqual([s["tile"] for s in f.read_oam_slots(2)], [0xE0, 0xEA])

            # MaskSalesman ($E8) indoors in Room $11F uses Pack 6 ($CA, ravio7 SP6)
            self._ready_ensure(f, 6, 0, indoors=1, room=0x11F)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x11F)
            f.call_long(self.labels["Oracle_AbyssGbcNpc_MaskSalesman_Draw"], x=2)
            hms_in = f.read_oam_slots(1)[0]
            self.assertEqual((hms_in["tile"], hms_in["prop"]), (0xCA, 0x2D))

            # MaskSalesman ($E8) outdoors uses Pack 4 ($CC, dragon7 SP6)
            self._ready_ensure(f, 4, 0, indoors=0, ow_area=0x57)
            f.setup_sprite(2, world=0x40, indoors=0, ow_area=0x57)
            f.call_long(self.labels["Oracle_AbyssGbcNpc_MaskSalesman_Draw"], x=2)
            hms_out = f.read_oam_slots(1)[0]
            self.assertEqual((hms_out["tile"], hms_out["prop"]), (0xCC, 0x2D))

            # Showcase variants (0..12) + 9-bit left-edge clipping (x = -8 -> 0x1F8 -> x9 bit = 1)
            self._ready_ensure(f, 7, 0, indoors=1, room=0x100)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x100, spr_x=0xFF8, cam_x=0x1000)
            expected_tiles = [0xC0, 0xC2, 0xC4, 0xC6, 0xC8, 0xCA, 0xCC, 0xCE, 0xE0, 0xE2, 0xE4, 0xE6, 0xE8]
            for vid, exp_tile in enumerate(expected_tiles):
                f.call_long(self.labels["Oracle_AbyssGbcNpc_DrawShowcaseVariant"], x=2, a=vid)
                slot = f.read_oam_slots(1)[0]
                self.assertEqual(slot["tile"], exp_tile)
                self.assertEqual(slot["x9"], 0x1F8)

            # Goron ($F2) subtype 0/1: $0D80=0 curled ($C6), $0D80=1 awake ($C0), subtype>=2 -> vanilla $2CE792
            self._ready_ensure(f, 4, 1, indoors=0, ow_area=0x5E)
            f.setup_sprite(2, world=0x40, indoors=0, ow_area=0x5E, subtype=1)
            f.put(0x0D80 + 2, 0)
            f.traps.clear()
            f.traps[0x2CE7CE] = "bank2c_resume"
            hit = f.call_long(self.labels["Oracle_AbyssGbcNpc_Goron_Main"], x=2)
            self.assertEqual(hit, 0x2CE7CE)
            self.assertEqual(f.cpu.db, 0x2C)
            self.assertEqual(f.read_oam_slots(1)[0]["tile"], 0xC6)
            f.put(0x0D80 + 2, 1)
            hit = f.call_long(self.labels["Oracle_AbyssGbcNpc_Goron_Main"], x=2)
            self.assertEqual(hit, 0x2CE7CE)
            self.assertEqual(f.read_oam_slots(1)[0]["tile"], 0xC0)
            f.setup_sprite(2, world=0x40, indoors=0, ow_area=0x5E, subtype=2)
            f.traps = {0x2CE792: "punch_goron"}
            self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_Goron_Main"], x=2), 0x2CE792)

            # Remaining Abyss actors: Cucco ($0B), SmallFairy ($E3), HintNpc/Scholar ($28), SickKid ($1F), BombShop ($B5), Vasu ($D7), Smithy ($1A), DekuScrub ($A0)
            self._ready_ensure(f, 5, 1, indoors=0, ow_area=0x51)
            f.setup_sprite(2, world=0x40, indoors=0, ow_area=0x51)
            f.traps = {0x06A5D7: "cucco_resume"}
            self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_Cucco_Main"], x=2), 0x06A5D7)
            self.assertEqual(f.read_oam_slots(1)[0]["tile"], 0xC0)

            self._ready_ensure(f, 5, 1, indoors=0, ow_area=0x76)
            f.setup_sprite(2, world=0x40, indoors=0, ow_area=0x76)
            f.traps = {0x06DC64: "smithy_rts"}
            self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_Smithy_Draw"], x=2), 0x06DC64)
            self.assertEqual(f.read_oam_slots(1)[0]["tile"], 0xCC)

            self._ready_ensure(f, 2, 0, indoors=1, room=0x115)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x115)
            # Also verify $06:CFAA -> RTS executes $06:DC5B RTL cleanly with balanced stack!
            f.stubs[0x06CFAA] = "RTS_to_06DC5B"
            orig_read = f.read
            try:
                f.read = lambda a: 0x60 if a == 0x06CFAA else orig_read(a)
                f.traps = {}
                self.assertIsNone(f.call_long(self.labels["Oracle_AbyssGbcNpc_SmallFairy_Main"], x=2))
            finally:
                f.read = orig_read
                f.stubs.pop(0x06CFAA, None)
            f.traps = {0x06CFAA: "smallfairy_resume"}
            self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_SmallFairy_Main"], x=2), 0x06CFAA)
            self.assertEqual(f.read_oam_slots(1)[0]["tile"], 0xCC)

            self._ready_ensure(f, 6, 0, indoors=1, room=0x107)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x107)
            f.traps = {0x06AD72: "hint_resume"}
            self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_HintNpc_Main"], x=2), 0x06AD72)
            self.assertEqual(f.read_oam_slots(1)[0]["tile"], 0xC8)  # Library Scholar in $107

            self._ready_ensure(f, 6, 0, indoors=1, room=0x102)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x102)
            f.traps = {0x06B950: "saria_resume"}
            self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_SickKid_Main"], x=2), 0x06B950)
            self.assertEqual(f.read_oam_slots(1)[0]["tile"], 0xC6)

            f.traps.clear()
            self.assertIsNone(f.call_jsr_hook(self.labels["Oracle_Sprite_Vasu_Draw"], x=2, db=0x30))
            self.assertEqual([s["tile"] for s in f.read_oam_slots(2)], [0xC4, 0xE4])

            self._ready_ensure(f, 6, 0, indoors=1, room=0x11C)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x11C)
            f.traps = {0x1EE2E4: "bombshop_shadow_rts"}
            self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_BombShop_Draw"], x=2), 0x1EE2E4)
            self.assertEqual([s["tile"] for s in f.read_oam_slots(2)], [0xCE, 0xEE])

            self._ready_ensure(f, 4, 0, indoors=1, room=0x100)
            f.setup_sprite(2, world=0x40, indoors=1, room=0x100)
            self.assertIsNone(f.call_jsr_hook(self.labels["Oracle_Sprite_DekuScrub_Draw"], x=2, db=0x31))
            self.assertEqual([s["tile"] for s in f.read_oam_slots(2)], [0xC8, 0xE2])

            # In-place JSR hooks return cleanly via Bank $30/$31/$32 RTS
            self._ready_ensure(f, 5, 1, indoors=0, ow_area=0x5B)
            f.setup_sprite(2, world=0x40, indoors=0, ow_area=0x5B)
            f.traps.clear()
            ret = f.call_jsr_hook(self.labels["Oracle_Sprite_EonDog_Draw"], x=2, db=0x31)
            self.assertIsNone(ret)
            self.assertFalse(f.cpu.c)  # Dog CLC so shadow draws!
            self.assertEqual(f.read_oam_slots(1)[0]["tile"], 0xC6)
        finally:
            f.close()

    def test_light_world_and_special_ow_non_regression(self) -> None:
        f = self.new_fix()
        try:
            for world in (0x00, 0x80):
                # Fill sentinel state that MUST remain 0-byte mutated in LW / Special OW
                f.put(0x0412, 0x10)
                f.put(0x7EC2FF, 0x37)
                f.word(0x7EC6A2, 0x2222)
                f.word(0x7EC6C2, 0x3333)
                f.ram[0x15FC2:0x15FC9] = b"\x5A" * 7

                # 1. Vanilla-hooked JSL/JML targets fall cleanly to vanilla
                f.setup_sprite(2, world=world, indoors=1, room=0x122)
                f.traps = {
                    0x05DCA2: "argue_vanilla",
                    0x0DD4A4: "fortune_vanilla",
                    0x06DBF0: "shop_vanilla",
                    0x1EE2CC: "bombshop_vanilla",
                    0x06B30E: "smithy_vanilla",
                    0x2CE792: "goron_vanilla",
                    0x06A5C2: "cucco_vanilla",
                    0x06AD6F: "hint_vanilla",
                    0x06B94C: "sickkid_vanilla",
                    0x06CF94: "smallfairy_vanilla",
                }
                self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_ArgueBros_Draw"], x=2), 0x05DCA2)
                self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_Syrup_Draw"], x=2), 0x0DD4A4)
                self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_Shopkeeper_Draw"], x=2), 0x06DBF0)
                self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_BombShop_Draw"], x=2), 0x1EE2CC)
                self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_Smithy_Draw"], x=2), 0x06B30E)
                self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_Goron_Main"], x=2), 0x2CE792)
                self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_Cucco_Main"], x=2), 0x06A5C2)
                self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_HintNpc_Main"], x=2), 0x06AD6F)
                self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_SickKid_Main"], x=2), 0x06B94C)
                self.assertEqual(f.call_long(self.labels["Oracle_AbyssGbcNpc_SmallFairy_Main"], x=2), 0x06CF94)

                # 2. MaskSalesman falls cleanly into Sprite_MaskSalesman_Long+5 preserving $1B and DBR=$30
                f.traps = {self.labels["Oracle_Sprite_MaskSalesman_Long"] + 5: "hms_vanilla"}
                hit = f.call_long(self.labels["Oracle_Sprite_MaskSalesman_Long"], x=2)
                self.assertEqual(hit, self.labels["Oracle_Sprite_MaskSalesman_Long"] + 5)
                self.assertEqual(f.cpu.db, 0x30)

                # 3. Single-PC JSR draw hooks execute Sprite_PrepOamCoord and resume at +4
                for hook_name, bank in (
                    ("Oracle_Sprite_EonDog_Draw", 0x31),
                    ("Oracle_GreatFairy_DrawCore", 0x32),
                    ("Oracle_Sprite_WindmillGuy_Draw", 0x30),
                    ("Oracle_Sprite_DekuScrub_Draw", 0x31),
                    ("Oracle_Sprite_Vasu_Draw", 0x30),
                ):
                    addr = self.labels[hook_name]
                    f.traps = {addr + 4: hook_name}
                    hit = f.call_jsr_hook(addr, x=2, db=bank)
                    self.assertEqual(hit, addr + 4, hook_name)
                    self.assertIn("Sprite_PrepOamCoord", f.calls)

                # Assert zero Abyss mutation on Light World / Special OW
                self.assertEqual(f.get(0x0412), 0x10)
                self.assertEqual(f.get(0x7EC2FF), 0x37)
                self.assertEqual(f.rword(0x7EC6A2), 0x2222)
                self.assertEqual(f.rword(0x7EC6C2), 0x3333)
                self.assertEqual(bytes(f.ram[0x15FC2:0x15FC9]), b"\x5A" * 7)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
