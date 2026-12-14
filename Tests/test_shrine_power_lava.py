#!/usr/bin/env python3
"""Compiled 65816 + asset contract tests for Shrine of Power animated molten lava
and the dungeon HUD $16 dirty-gating fixes that unlock NMI AnimBG DMA indoors.

Covers:
  1. GlobalCollisionTables.asm ($02811E[$0D] == $5D, replacing corrupted $5E).
  2. shrine_power_lava_anim.lz2 LC-LZ2 roundtrip (1,536 B = 64 3bpp tiles,
     zero transparent color-0 holes across all 3 animation frames of $1B6-$1B9,
     3 distinct scrolling magma phases).
  3. Dungeons/shrine_power_lava.asm (ShrinePower_RemapLavaAnim at $698800-$698FFF):
     remaps $005D ONLY for Light-World indoor Shrine of Power rooms ($73-$76, $83-$86);
     zero bleed onto Shrine of Courage ($53), Abyss ($40), D6, $10D, outdoors, or !=$5D.
  4. Menu/menu_hud.asm (FloorIndicator / FloorIndicator_Draw_Impl / FloorIndicator_Hide_Impl):
     dirty-gates $16 on both active (1F/B1) and hidden ($007F) dungeon frames so
     VBlank_BudgetRem stays >= 1,024 B for NMI AnimBG DMA in every dungeon.
  5. Overworld/time_system.asm (Refill_MaybeSetHudDirty / HUD_NMIUpload):
     ignores vanilla indoor $04B4 == 0 when $1B != 0 so dungeon frames stay steady.
  6. Dungeons/wall_profile_selector.asm (PowerStairQueueBg at $02:8E1D -> Bank $44):
     copies the 4 overlapping animated lava tiles ($1B6-$1B9 -> $7F:1EC0..$7F:1F3F)
     before publishing NMI mode $0A on Shrine of Power $074 <-> $075 spiral stairs,
     while leaving all non-Power/excluded stairs byte-identical to vanilla.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
for p in (TESTS_DIR, ROOT / "Scripts" / "Generate"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from test_bosses_sfx_polish import CpuHarness, find_asar, get_lakesnes_lib, lorom_pc, parse_sym  # noqa: E402
from test_hud_clock_12h import DmaCapturingHarness, extract_block  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402

SHRINE_ROOMS = {0x73, 0x74, 0x75, 0x76, 0x83, 0x84, 0x85, 0x86}
LAVA_LZ2 = (
    ROOT
    / "Data/graphics/editable/mc_kits/shrine_power_earth_boulders/shrine_power_lava_anim.lz2"
)


VANILLA_STAIR_STATE5 = bytes([0xA9, 0x0A, 0x85, 0x17, 0x8D, 0x10, 0x07, 0xE6, 0xB0, 0x60])
POWER_STAIR_PHASES = (0xA680, 0xAA80, 0xAE80)


def _expand_3bpp_to_4bpp(raw_3bpp: bytes) -> bytes:
    """Convert SNES 3bpp tiles (24 B/tile) to 4bpp tiles (32 B/tile, plane 3 = 0)."""
    assert len(raw_3bpp) % 24 == 0
    out = bytearray()
    for off in range(0, len(raw_3bpp), 24):
        out.extend(raw_3bpp[off : off + 16])
        for row in range(8):
            out.append(raw_3bpp[off + 16 + row])
            out.append(0x00)
    return bytes(out)


class StairTraceHarness(CpuHarness):
    """CpuHarness subclass that records WRAM write offsets and $7E:A600-$7E:B2FF reads."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int], default_db: int = 0x02):
        self.write_offsets: list[int] = []
        self.anim_reads: list[int] = []
        super().__init__(lib, rom, labels, default_db=default_db)

    def clear_trace(self) -> None:
        self.write_offsets.clear()
        self.anim_reads.clear()

    def read(self, a: int) -> int:
        if 0x7EA600 <= a < 0x7EB300:
            self.anim_reads.append(a)
        return super().read(a)

    def write(self, a: int, v: int) -> None:
        off = self.ram_offset(a)
        if off is not None:
            self.write_offsets.append(off)
        super().write(a, v)


def _assemble(
    asm_src: str,
    work: Path,
    preimages: dict[int, bytes] | None = None,
) -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    assert asar is not None, "asar not found on PATH"
    work.mkdir(parents=True, exist_ok=True)
    asm_path = work / "fixture.asm"
    rom_path = work / "fixture.sfc"
    sym_path = work / "fixture.sym"
    buf = bytearray(0x80 * 0x8000)
    if preimages:
        for snes_addr, data in preimages.items():
            pc = lorom_pc(snes_addr)
            buf[pc : pc + len(data)] = data
    rom_path.write_bytes(bytes(buf))
    asm_path.write_text(asm_src, encoding="utf-8")
    res = subprocess.run(
        [
            asar,
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            f"--symbols-path={sym_path}",
            f"-I{ROOT}",
            str(asm_path),
            str(rom_path),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
    return rom_path.read_bytes(), parse_sym(sym_path)


class ShrinePowerLavaAndDungeonAnimBgTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-shrine-lava-")
        cls.tmp = Path(cls._tmp.name)

        # 1. Assemble Dungeons/shrine_power_lava.asm standalone at $698800
        lava_asm = """lorom
!DISABLE_SPRITES = 0
; Distinct sentinel for the Dodongo sheet pointer in this isolated remap test.
KD_WakeSheet = $6A9000
org $008000
incsrc "Dungeons/shrine_power_lava.asm"
"""
        cls.lava_rom, cls.lava_syms = _assemble(lava_asm, cls.tmp / "lava")

        # 2. Assemble FloorIndicator ($0AFD0C + $0AFD90) + Bank $2E Draw/Hide helpers
        mh_src = (ROOT / "Menu/menu_hud.asm").read_text(encoding="utf-8")
        draw_hide_block = extract_block(mh_src, "FloorIndicator_Draw_Impl:", "pushpc")
        floor_block = extract_block(mh_src, "org $0AFCE0", "pullpc")
        floor_asm = f"""lorom
!FloorTop = $7EC7DE
!FloorBot = $7EC81E
org $2E8300
{draw_hide_block}
; FloorIndicator ambient write (Overworld/weather_system.asm): outside the
; Part 0 boat rooms it stores SFX1 $05, as the old inline code did.
Weather_FloorIndicatorSFX1:
  LDA.b #$05 : STA.l $7E012D : RTL
{floor_block}
"""
        cls.floor_rom, cls.floor_syms = _assemble(floor_asm, cls.tmp / "floor")

        # 3. Assemble HUD_NMIUpload + Refill_MaybeSetHudDirty for indoor $1B+$04B4 proof
        ts_src = (ROOT / "Overworld/time_system.asm").read_text(encoding="utf-8")
        hud_block = extract_block(
            ts_src,
            "DrawClockToHudLong:",
            "; =========================================================\n\nOverworld_SetFixedColAndScroll",
        )
        refill_block = extract_block(ts_src, "Refill_MaybeSetHudDirty:", "pushpc")
        hud_asm = f"""lorom
incsrc "Config/module_flags.asm"
incsrc "Config/feature_flags.asm"
incsrc "Core/symbols.asm"
struct TimeState $7EE000
  .Hours:   skip 1
  .Minutes: skip 1
  .Speed:   skip 1
endstruct
org $348000
; The isolated HUD fixture has no item graphics uploader.
TradingQuest_NmiHudChr_Long:
RocsCape_HudIconNmiUpload:
  RTL
{hud_block}
{refill_block}
TestRefillEntry:
  PHB
  JML Refill_MaybeSetHudDirty
"""
        cls.hud_rom, cls.hud_syms = _assemble(hud_asm, cls.tmp / "hud")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_01_global_collision_table_blockset_0d_uses_sheet_5d(self) -> None:
        gct = (ROOT / "Dungeons/Collision/GlobalCollisionTables.asm").read_text(encoding="utf-8")
        m = re.search(r"org\s+\$02811E\s+(?:;[^\n]*\n|\s)*db\s+([^\n;]+)", gct)
        self.assertIsNotNone(m, "Could not locate $02811E animated sheet table")
        entries = [tok.strip().upper() for tok in m.group(1).split(",") if tok.strip()]
        self.assertGreaterEqual(len(entries), 0x0E)
        self.assertEqual(entries[0x07], "$5D", "Shrine of Courage blockset $07 must keep $5D")
        self.assertEqual(entries[0x0D], "$5D", "Shrine of Power blockset $0D must use $5D (not corrupted $5E)")

    def test_02_capcom_lava_lz2_roundtrip_3frames_no_transparent_holes(self) -> None:
        self.assertTrue(LAVA_LZ2.exists(), f"Missing {LAVA_LZ2}")
        comp = LAVA_LZ2.read_bytes()
        self.assertLessEqual(len(comp), 1024, f"Compressed lava sheet unexpectedly large: {len(comp)} B")
        raw, end_off = mck.lz2_mod.decompress(comp, 0)
        self.assertEqual(end_off, len(comp), "LC-LZ2 stream must consume entire file cleanly")
        self.assertEqual(len(raw), 64 * 24, "Expected 64 3bpp tiles (1,536 B)")

        # Tiles $1B6-$1B9 map to tile indices 6..9 (frame 0), 22..25 (frame 1), 38..41 (frame 2)
        frames = []
        for frame_idx, base_tile in enumerate((6, 22, 38)):
            frame_bytes = bytearray()
            for t in range(base_tile, base_tile + 4):
                tile_raw = raw[t * 24 : (t + 1) * 24]
                frame_bytes.extend(tile_raw)
                # Decode 3bpp pixels and confirm zero color-0 transparent holes
                for row in range(8):
                    p0 = tile_raw[row * 2]
                    p1 = tile_raw[row * 2 + 1]
                    p2 = tile_raw[16 + row]
                    for bit in range(7, -1, -1):
                        px = ((p0 >> bit) & 1) | (((p1 >> bit) & 1) << 1) | (((p2 >> bit) & 1) << 2)
                        self.assertNotEqual(
                            px,
                            0,
                            f"Transparent color-0 pixel in frame {frame_idx} tile {t} row {row}",
                        )
            frames.append(bytes(frame_bytes))
        self.assertEqual(len(set(frames)), 3, "All 3 molten lava animation frames must be distinct")

    def test_03_shrine_lava_remap_strict_8_room_scope(self) -> None:
        h = CpuHarness(self.lib, self.lava_rom, self.lava_syms, default_db=0x00)
        try:
            fn = self.lava_syms["ShrinePower_RemapLavaAnim"]
            sheet_addr = self.lava_syms["ShrinePower_LavaAnimSheet"]
            self.assertEqual(fn >> 16, 0x69, "ShrinePower_RemapLavaAnim must reside in Bank $69")
            self.assertGreaterEqual(fn, 0x698800)
            self.assertLess(sheet_addr, 0x699000)

            def run_case(sheet: int, indoors: int, world: int, room: int) -> int:
                h.put(0x7E001B, indoors)
                h.put(0x7EF3CA, world)
                h.put(0x7E00A0, room & 0xFF)
                h.put(0x7E00A1, (room >> 8) & 0xFF)
                h.put(0x7E00C8, 0xAA)
                h.put(0x7E00C9, 0xBB)
                h.put(0x7E00CA, 0xCC)
                h.call_jsl(fn, db=0x00, mf=True, xf=False, x=sheet)
                self.assertEqual(h.cpu.x, sheet, "ShrinePower_RemapLavaAnim must preserve X")
                return h.get(0x7E00C8) | (h.get(0x7E00C9) << 8) | (h.get(0x7E00CA) << 16)

            # All 8 Light-World indoor Shrine of Power rooms remap Sheet $5D -> ShrinePower_LavaAnimSheet
            for rid in sorted(SHRINE_ROOMS):
                self.assertEqual(
                    run_case(0x005D, 1, 0x00, rid),
                    sheet_addr,
                    f"Room ${rid:02X} must remap Sheet $5D to Capcom lava",
                )

            # The Dodongo chamber uses its own wake sheet for all three frames.
            for sheet in (0x5D, 0x5E, 0x5F):
                self.assertEqual(run_case(sheet, 1, 0, 0xC8), 0x6A9000)

            # Zero bleed onto Shrine of Courage ($53), Abyss volcanic rooms, D6, adjacent IDs, DW, outdoors, $1xx, !=$5D
            sentinel = 0xCCBBAA
            for desc, args in (
                ("Shrine of Courage $53", (0x005D, 1, 0x00, 0x0053)),
                ("Abyss $004", (0x005D, 1, 0x00, 0x0004)),
                ("Abyss $013", (0x005D, 1, 0x00, 0x0013)),
                ("Adjacent $72", (0x005D, 1, 0x00, 0x0072)),
                ("D6 $77", (0x005D, 1, 0x00, 0x0077)),
                ("Adjacent $82", (0x005D, 1, 0x00, 0x0082)),
                ("D6 $87", (0x005D, 1, 0x00, 0x0087)),
                ("Cave $10D", (0x005D, 1, 0x00, 0x010D)),
                ("Room $173 (high byte != 0)", (0x005D, 1, 0x00, 0x0173)),
                ("Room $184 (high byte != 0)", (0x005D, 1, 0x00, 0x0184)),
                ("Dark World $40 on $84", (0x005D, 1, 0x40, 0x0084)),
                ("Outdoors $1B=0 on $84", (0x005D, 0, 0x00, 0x0084)),
                ("Wrong sheet $5E on $84", (0x005E, 1, 0x00, 0x0084)),
                ("Wrong sheet $5C on $84", (0x005C, 1, 0x00, 0x0084)),
            ):
                self.assertEqual(run_case(*args), sentinel, f"Unexpected remap for {desc}")
        finally:
            self.lib.cpu_free(h.p)

    def test_04_floor_indicator_dirty_gates_hud16_in_dungeons(self) -> None:
        h = CpuHarness(self.lib, self.floor_rom, self.floor_syms, default_db=0x00)
        try:
            floor_entry = 0x0AFD0C
            hide_entry = 0x0AFD90
            self.assertEqual(self.floor_syms["FloorIndicator_hide_indicator"], hide_entry)

            # Start blank ($007F) in Room $84 on 1F ($A3=0, $A4=0, $04A0=1)
            for addr in (0x7EC7DE, 0x7EC7E0, 0x7EC81E, 0x7EC820):
                h.put16(addr, 0x007F)
            h.put(0x7EF3C5, 0x03)
            h.put16(0x00A0, 0x0084)
            h.put(0x00A3, 0x00)
            h.put(0x00A4, 0x00)
            h.put(0x04A0, 0x01)
            h.put(0x0016, 0x00)

            # Frame 1: draws "1F" and sets $16 = 1
            h.call_jsl(floor_entry, db=0x07, mf=True, xf=True)
            self.assertEqual(h.get(0x0016), 0x01, "First active 1F frame must increment $16")
            self.assertEqual(h.cpu.db, 0x07, "FloorIndicator must preserve caller DBR")
            self.assertEqual(h.get16(0x7EC7E0), 0x250F)
            self.assertEqual(h.get16(0x7EC820), 0x251F)

            # Frame 2..10 (steady active 1F): must NOT increment $16!
            h.put(0x0016, 0x00)
            h.call_jsl(floor_entry, db=0x07, mf=True, xf=True)
            self.assertEqual(h.get(0x0016), 0x00, "Steady active 1F frame must skip $16")

            # Switching to basement B1 ($A3=$FF, $A4=$FF) dirties once, then skips steady
            h.put(0x00A3, 0xFF)
            h.put(0x00A4, 0xFF)
            h.put(0x0016, 0x00)
            h.call_jsl(floor_entry, db=0x07, mf=True, xf=True)
            self.assertEqual(h.get(0x0016), 0x01, "Transition to B1 must increment $16")
            self.assertEqual(h.get16(0x7EC7DE), 0x251E)
            self.assertEqual(h.get16(0x7EC81E), 0x2520)

            h.put(0x0016, 0x00)
            h.call_jsl(floor_entry, db=0x07, mf=True, xf=True)
            self.assertEqual(h.get(0x0016), 0x00, "Steady active B1 frame must skip $16")

            # Timer expires ($04A0=0): first hide frame clears cells & increments $16 once
            h.put(0x04A0, 0x00)
            h.put(0x0016, 0x00)
            h.call_jsl(floor_entry, db=0x07, mf=True, xf=True)
            self.assertEqual(h.get(0x0016), 0x01, "First hide frame must clear cells and increment $16")
            for addr in (0x7EC7DE, 0x7EC7E0, 0x7EC81E, 0x7EC820):
                self.assertEqual(h.get16(addr), 0x007F)

            # Subsequent hidden steady frames MUST skip $16 (unlocks NMI AnimBG DMA in dungeons!)
            h.put(0x0016, 0x00)
            h.call_jsl(floor_entry, db=0x07, mf=True, xf=True)
            self.assertEqual(h.get(0x0016), 0x00, "Already-hidden steady dungeon frame must skip $16")
            h.call_jsl(hide_entry, db=0x00, mf=False, xf=False)
            self.assertEqual(h.get(0x0016), 0x00, "Direct .hide_indicator call when already blank must skip $16")
        finally:
            self.lib.cpu_free(h.p)

    def test_05_indoor_zero_04b4_does_not_force_hud16(self) -> None:
        h = DmaCapturingHarness(self.lib, self.hud_rom, self.hud_syms, default_db=0x00)
        try:
            refill_entry = self.hud_syms["TestRefillEntry"]
            nmi_upload = self.hud_syms["HUD_NMIUpload"]

            # Indoors ($1B=1) with vanilla dungeon-loaded $04B4 == 0x00
            h.put(0x10, 0x07)
            h.put(0x11, 0x00)
            h.put(0x1B, 0x01)
            h.put(0x04B4, 0x00)
            h.put(0x7EC73A, 0x6F)
            h.put(0x7EC9D7, 0x01)
            h.put(0x7EC87A, 0x01)
            h.put(0x7EE000, 0x08)
            h.put(0x7F5674, 0x00)
            h.call_jsl(nmi_upload, db=0x00, mf=True, xf=False)
            self.assertEqual(h.get(0x7EC9D7), 0x00, "HUD_NMIUpload must clear HudBufferDirty indoors when $04B4=0")

            h.put(0x16, 0x00)
            h.call_jsl(refill_entry, db=0x0D, mf=False, xf=False)
            self.assertEqual(h.get(0x16), 0x00, "Refill_MaybeSetHudDirty must skip $16 indoors when $04B4=0")

            # Outdoors ($1B=0) with active big timer ($04B4=0x10) still triggers $16!
            h.put(0x10, 0x09)
            h.put(0x1B, 0x00)
            h.put(0x04B4, 0x10)
            h.put(0x7EC9D8, 0x09)
            h.put(0x16, 0x00)
            h.call_jsl(refill_entry, db=0x0D, mf=False, xf=False)
            self.assertEqual(h.get(0x16), 0x01, "Outdoors active timer ($04B4 != $FF) must still increment $16")
        finally:
            self.lib.cpu_free(h.p)


class PowerStairQueueBgTests(unittest.TestCase):
    """PowerStairQueueBg ($02:8E1D -> Bank $44), standalone so it does not share
    the other fixtures' assembly in ShrinePowerLavaAndDungeonAnimBgTests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-power-stair-")
        cls.tmp = Path(cls._tmp.name)

        # Assemble PowerStairQueueBg ($02:8E1D hook + Bank $44 body) vs unhooked vanilla control
        wps_src = (ROOT / "Dungeons/wall_profile_selector.asm").read_text(encoding="utf-8")
        # Locate by the PowerStairQueueBg hook (pushpc .. org $028E1D ... name=PowerStairQueueBg),
        # not by comment text, through the end of the Bank $44 routines.
        hook_at = wps_src.index("name=PowerStairQueueBg")
        block_start = wps_src.rindex("pushpc", 0, hook_at)
        block_end = wps_src.index("assert WallSel_Data_End-WallSel_Data", hook_at)
        power_stair_block = wps_src[block_start:block_end]
        assert "PowerStairQueueBg:" in power_stair_block
        stair_asm = f"""lorom
org $44F5B2
{power_stair_block}
PowerStairQueueBg_End:
"""
        cls.stair_rom, cls.stair_syms = _assemble(
            stair_asm,
            cls.tmp / "power_stair",
            preimages={0x028E1D: VANILLA_STAIR_STATE5},
        )
        vanilla_buf = bytearray(0x80 * 0x8000)
        vanilla_pc = lorom_pc(0x028E1D)
        vanilla_buf[vanilla_pc : vanilla_pc + len(VANILLA_STAIR_STATE5)] = VANILLA_STAIR_STATE5
        cls.stair_vanilla_rom = bytes(vanilla_buf)
        lava_comp = LAVA_LZ2.read_bytes()
        lava_raw, lava_end = mck.lz2_mod.decompress(lava_comp, 0)
        assert lava_end == len(lava_comp) and len(lava_raw) == 64 * 24
        cls.lava_4bpp = _expand_3bpp_to_4bpp(lava_raw)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _run_power_stair_case(
        self,
        rom: bytes,
        labels: dict[str, int],
        *,
        room: int,
        previous: int,
        phase: int,
        module: int = 0x07,
        sub: int = 0x0E,
        indoors: int = 0x01,
        world: int = 0x00,
        anim_dest: int = 0x3B00,
        pointer_override: int | None = None,
        synthetic: bool = False,
        expect_apply: bool = True,
    ) -> tuple[tuple[object, ...], bytes, bytes]:
        """Returns (exit ABI, WRAM outside $7F:1E00..$7F:1FFF and the stack, the 512 B window
        $7F:1E00..$7F:1FFF). Lava tiles are window[$C0:$140] ($7F:1EC0..$7F:1F3F)."""
        h = StairTraceHarness(self.lib, rom, labels, default_db=0x02)
        try:
            h.put(0x10, module)
            h.put(0x11, sub)
            h.put(0x1B, indoors)
            h.put(0x7EF3CA, world)
            h.put(0xB0, 0x05)
            h.put16(0xA0, room)
            h.put16(0xA2, previous)
            h.put16(0x0134, anim_dest)
            anim_ptr = POWER_STAIR_PHASES[phase] if pointer_override is None else pointer_override
            h.put16(0x0ADC, anim_ptr)

            # Seed animated lava WRAM ($7E:A67F..$7E:B280) with sentinels + all 3 phases.
            h.ram[0xA67F:0xB281] = bytes((i * 19 + 71) & 0xFF for i in range(0x0C02))
            for idx, ptr in enumerate(POWER_STAIR_PHASES):
                start = idx * 512
                h.ram[ptr : ptr + 512] = self.lava_4bpp[start : start + 512]
            if synthetic:
                ptr = POWER_STAIR_PHASES[phase] + 0x00C0
                h.ram[ptr : ptr + 128] = bytes((i + 31 * phase + 7) & 0xFF for i in range(128))

            # Seed $7F:0FFF..$7F:2000 staging window + 1-byte sentinels with distinct non-lava bytes.
            h.ram[0x10FFF:0x12001] = bytes((i * 29 + 113) & 0xFF for i in range(0x1002))
            original_ram = bytes(h.ram)

            expected_window = bytearray(original_ram[0x11000:0x12000])
            if expect_apply:
                # Row 628: all 512 B of the active phase ($7E:($0ADC)) -> $7F:1E00 (VRAM $3B00).
                expected_window[0x0E00:0x1000] = original_ram[anim_ptr : anim_ptr + 0x200]

            h.cpu.c = True
            h.cpu.v = True
            h.cpu.i = True
            h.clear_trace()
            h.call_jsr(0x028E1D, db=0x02, mf=True, xf=True, a=0x53, x=0x46, y=0x39)

            self.assertEqual(h.get(0x17), 0x0A, "State 5 must publish NMI mode $0A to $17")
            self.assertEqual(h.get(0x0710), 0x0A, "Vanilla epilogue must mirror $0A to $0710")
            self.assertEqual(h.get(0xB0), 0x06, "Vanilla epilogue must advance $B0 from 5 to 6")

            # ABI preservation: M8/X8, DB=$02, SP restored, X/Y/C/V/I untouched, A=$000A.
            self.assertEqual(h.cpu.a, 0x000A)
            self.assertEqual(h.cpu.x, 0x46)
            self.assertEqual(h.cpu.y, 0x39)
            self.assertEqual(h.cpu.db, 0x02)
            self.assertEqual(h.cpu.sp, 0x01FF)
            self.assertTrue(h.cpu.mf)
            self.assertTrue(h.cpu.xf)
            self.assertTrue(h.cpu.c)
            self.assertTrue(h.cpu.v)
            self.assertTrue(h.cpu.i)

            # Staging window ($7F:1000..$7F:1FFF), sentinels ($7F:0FFF/$7F:2000), and source ($7E:A67F..$7E:B280).
            self.assertEqual(
                bytes(h.ram[0x10FFF:0x12001]),
                original_ram[0x10FFF:0x11000] + bytes(expected_window) + original_ram[0x12000:0x12001],
            )
            self.assertEqual(bytes(h.ram[0xA67F:0xB281]), original_ram[0xA67F:0xB281])

            # Write bounds and ordering: staging copy must finish strictly before $17 = $0A.
            allowed = {0x17, 0x0710, 0xB0} | set(range(0x180, 0x200))
            if expect_apply:
                allowed.update(range(0x11E00, 0x12000))
            unexpected = sorted(set(h.write_offsets) - allowed)
            self.assertEqual(unexpected, [], f"Unexpected WRAM writes: {[hex(x) for x in unexpected]}")

            staging_writes = [off for off in h.write_offsets if 0x11E00 <= off < 0x12000]
            if expect_apply:
                src_addr = 0x7E0000 + anim_ptr
                self.assertEqual(h.anim_reads, list(range(src_addr, src_addr + 0x200)))
                self.assertEqual(staging_writes, list(range(0x11E00, 0x12000)))
                last_staging_idx = max(i for i, off in enumerate(h.write_offsets) if 0x11E00 <= off < 0x12000)
                mode_idx = h.write_offsets.index(0x17)
                self.assertLess(
                    last_staging_idx,
                    mode_idx,
                    "All 512 staging bytes must be written before publishing $17 = $0A",
                )
            else:
                self.assertEqual(h.anim_reads, [])
                self.assertEqual(staging_writes, [])

            abi = (
                h.cpu.a,
                h.cpu.x,
                h.cpu.y,
                h.cpu.sp,
                h.cpu.dp,
                h.cpu.k,
                h.cpu.db,
                h.cpu.c,
                h.cpu.z,
                h.cpu.v,
                h.cpu.n,
                h.cpu.i,
                h.cpu.d,
                h.cpu.xf,
                h.cpu.mf,
                h.cpu.e,
            )
            invariant_ram = bytes(h.ram[:0x180] + h.ram[0x200:0x11E00] + h.ram[0x12000:])
            return abi, invariant_ram, bytes(h.ram[0x11E00:0x12000])
        finally:
            self.lib.cpu_free(h.p)

    def test_06_power_stair_queues_lava_both_directions_and_all_phases(self) -> None:
        entry = self.stair_syms["PowerStairQueueBg"]
        end = self.stair_syms["PowerStairQueueBg_End"]
        self.assertEqual(entry, 0x44F5B2)
        self.assertLessEqual(end, 0x44F700, "PowerStairQueueBg must stay inside Bank $44 WallSel slot")
        hook_pc = lorom_pc(0x028E1D)
        self.assertEqual(self.stair_rom[hook_pc : hook_pc + 4], bytes([0x22, 0xB2, 0xF5, 0x44]))
        self.assertEqual(self.stair_rom[hook_pc + 4 : hook_pc + 10], VANILLA_STAIR_STATE5[4:])

        for phase in range(3):
            phase_frame = self.lava_4bpp[phase * 512 : phase * 512 + 512]
            expected_lava = phase_frame[0x00C0:0x0140]
            for room, previous in ((0x0074, 0x0075), (0x0075, 0x0074)):
                # Negative control: unhooked vanilla $02:8E1D leaves non-lava sheet $16 bytes at $7F:1EC0..$7F:1F3F.
                v_abi, v_inv, v_win = self._run_power_stair_case(
                    self.stair_vanilla_rom,
                    {},
                    room=room,
                    previous=previous,
                    phase=phase,
                    expect_apply=False,
                )
                self.assertNotEqual(v_win[0xC0:0x140], expected_lava)

                # Production PowerStairQueueBg copies the whole 512 B phase frame to $7F:1E00..$7F:1FFF;
                # the Power lava tiles at $7F:1EC0..$7F:1F3F equal the real Capcom lava for this phase.
                f_abi, f_inv, f_win = self._run_power_stair_case(
                    self.stair_rom,
                    self.stair_syms,
                    room=room,
                    previous=previous,
                    phase=phase,
                    expect_apply=True,
                )
                self.assertEqual(f_win[0xC0:0x140], expected_lava)
                self.assertEqual(f_win, phase_frame)
                self.assertEqual(f_abi, v_abi)
                self.assertEqual(f_inv, v_inv)

                s_abi, _, s_win = self._run_power_stair_case(
                    self.stair_rom,
                    self.stair_syms,
                    room=room,
                    previous=previous,
                    phase=phase,
                    synthetic=True,
                    expect_apply=True,
                )
                expected_synth = bytes((i + 31 * phase + 7) & 0xFF for i in range(128))
                self.assertEqual(s_win[0xC0:0x140], expected_synth)
                self.assertEqual(s_abi, v_abi)

                alt_abi, _, alt_win = self._run_power_stair_case(
                    self.stair_rom,
                    self.stair_syms,
                    room=room,
                    previous=previous,
                    phase=phase,
                    world=0x80,
                    indoors=0x02,
                    expect_apply=True,
                )
                self.assertEqual(alt_win[0xC0:0x140], expected_lava)
                self.assertEqual(alt_abi, v_abi)

    def test_07_power_stair_gating_negatives_untouched_and_widened_cases_copy(self) -> None:
        # Row 628 (reviews/row628.md): gating widened from Power $074<->$075 spiral stairs to every indoor $02:8E1D stair/fall.
        negative_cases: list[dict[str, int]] = []
        widened_cases: list[dict[str, int]] = [
            {"room": 0x0036, "previous": 0x0037, "phase": 0},  # D4 $037 -> $036
            {"room": 0x0037, "previous": 0x0036, "phase": 1},  # D4 $036 -> $037
        ]
        for phase in range(3):
            for room, previous in ((0x0074, 0x0075), (0x0075, 0x0074)):
                # Still-intended negatives: overworld, outdoors, $0134 != $3B00, non-phase $0ADC.
                for kwargs in (
                    {"module": 0x09},
                    {"indoors": 0x00},
                    {"anim_dest": 0x3A00},
                    {"anim_dest": 0x3B01},
                    {"pointer_override": POWER_STAIR_PHASES[phase] - 1},
                    {"pointer_override": POWER_STAIR_PHASES[phase] + 1},
                    {"pointer_override": POWER_STAIR_PHASES[phase] + 0x0200},
                    {"pointer_override": 0x0000},
                    {"pointer_override": 0xFF80},
                ):
                    negative_cases.append({"room": room, "previous": previous, "phase": phase, **kwargs})
                # Dropped gates, now positive: rooms other than $074/$075, $11=$00/$12, world $40.
                for bad_prev in (room, 0x0073, 0x0076, 0x0083, 0x0084, previous + 0x0100):
                    widened_cases.append({"room": room, "previous": bad_prev, "phase": phase})
                for bad_room in (0x0073, 0x0076, 0x0083, 0x0084, room + 0x0100):
                    widened_cases.append({"room": bad_room, "previous": previous, "phase": phase})
                for kwargs in ({"sub": 0x00}, {"sub": 0x12}, {"world": 0x40}):
                    widened_cases.append({"room": room, "previous": previous, "phase": phase, **kwargs})

        for case in negative_cases:
            # Harness asserts $17/$0710 = $0A and $7F:1E00..$7F:1FFF unchanged when expect_apply=False.
            v_abi, v_inv, v_win = self._run_power_stair_case(
                self.stair_vanilla_rom,
                {},
                expect_apply=False,
                **case,
            )
            f_abi, f_inv, f_win = self._run_power_stair_case(
                self.stair_rom,
                self.stair_syms,
                expect_apply=False,
                **case,
            )
            self.assertEqual(f_win, v_win, f"Negative case altered $7F:1E00..$7F:1FFF: {case}")
            self.assertEqual(f_abi, v_abi, f"Negative case altered exit CPU ABI: {case}")
            self.assertEqual(f_inv, v_inv, f"Negative case altered unrelated WRAM: {case}")

        for case in widened_cases:
            v_abi, v_inv, _ = self._run_power_stair_case(
                self.stair_vanilla_rom,
                {},
                expect_apply=False,
                **case,
            )
            # Harness asserts the full 512 B copy from the phase pointer, ordered before $17 = $0A.
            f_abi, f_inv, f_win = self._run_power_stair_case(
                self.stair_rom,
                self.stair_syms,
                expect_apply=True,
                **case,
            )
            phase = case["phase"]
            self.assertEqual(f_win, self.lava_4bpp[phase * 512 : phase * 512 + 512], f"Widened case did not copy: {case}")
            self.assertEqual(f_abi, v_abi, f"Widened case altered exit CPU ABI: {case}")
            self.assertEqual(f_inv, v_inv, f"Widened case altered unrelated WRAM: {case}")


if __name__ == "__main__":
    unittest.main()
