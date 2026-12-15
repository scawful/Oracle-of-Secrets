#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for Dungeons/mirror_shield_light.asm.

Covers Tick-11 pre-merge requirements & SYSTEMS_COMPAT_AUDIT.md §13:
  1. 32-byte MirrorLight_RoomTable + MirrorLight_FindRoom stride & 16-bit X indexing.
  2. Procedural BG1 quad_top shaft generation (CeilingSkylight45, NorthWallWindow45,
     NorthWallWindowVert) and quadrant-safe Stage 6/7 NMI VRAM streaming across tx=31->32.
  3. Dynamic MirrorLight_EvalGate kinds 0..4 and live 0->1 gate unlock flooding BG1.
  4. $EE-aware COLMAPA ($7F2000) vs COLMAPB ($7F3000) collision & shaft_layer gating.
  5. Persistent $7EF000,X solved sync across $0091 shutter re-entry and save reload.
  6. Complete isolation from $7EBD40..$7EBDBF (GFX_ITEMGET), relocated static OBJ VRAM
     ($FA..$FD @ $4FA0, $DF @ $4DF0), OAM tile IDs, and Stage 8 vanilla restore on exit.
  7. Case-2 Tempest_State guard, >96 px scanline HDMA without #$61 clamp, PPU $98..$9E restore.
  8. GustJar_NmiUpload .active branch chaining to MirrorLight_NmiUpload.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from d4_compiled_fight_check import Cpu, Fixture, load_lakesnes_lib

STUB_OAM_ALLOC_A = 0x0DBA80
STUB_NMI_TRY_SPEND = 0x68FE00


def _assemble(folder: Path) -> tuple[bytes, dict[str, int]]:
    image = bytearray(0x400000)
    rom_path = folder / "fixture.sfc"
    rom_path.write_bytes(image)
    asm = folder / "fixture.asm"
    asm.write_text(f"""lorom
Nmi_CustomDmaUsed = $7F5F90
NmiArbiter_TrySpend = $68FE00
!NMI_ARBITER_DEFINED = 1
Lens_Active = $7F5FE2
Tempest_State = $7F5FD1
!COL21_ITEMS_DEFINED = 1
Elev_Flags = $7F5FB3
!SKY_ELEV_WRAM_DEFINED = 1

incsrc "{ROOT / 'Dungeons' / 'mirror_shield_light.asm'}"

org $2B8000
Test_InvokeFrameTick:
  JSL MirrorLight_FrameTick
Test_InvokeFrameTick_Done:
  NOP
Test_InvokeNmiUpload:
  JSL MirrorLight_NmiUpload
Test_InvokeNmiUpload_Done:
  NOP
Test_InvokeRenderOam:
  JSL MirrorLight_RenderOam
Test_InvokeRenderOam_Done:
  NOP
org $20C000 ; fixture-only, same bank as MirrorLight ($208900), so JSR reaches it
Test_InvokeApplyCase2:
  PHB : LDA.b #$7E : PHA : PLB
  JSR MirrorLight_ApplyCase2Hdma
  PLB
Test_InvokeApplyCase2_Done:
  NOP
Test_InvokeIsCellBlocked:
  PHP : PHB
  LDA.b #$7E : PHA : PLB
  JSR MirrorLight_IsCellBlocked
  PLB
  BCS .blocked
  PLP : CLC : BRA Test_InvokeIsCellBlocked_Done
.blocked
  PLP : SEC
Test_InvokeIsCellBlocked_Done:
  NOP
""", encoding="utf-8")

    out_sym = folder / "fixture.sym"
    asar = shutil.which("asar") or "asar"
    res = subprocess.run(
        [asar, "--no-title-check", f"--symbols-path={out_sym}", "--symbols=wla", str(asm), str(rom_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")

    labels: dict[str, int] = {}
    in_labels = False
    for line in out_sym.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s == "[labels]":
            in_labels = True
            continue
        if s.startswith("["):
            in_labels = False
            continue
        if in_labels and s:
            addr_s, name = s.split(None, 1)
            bank_s, off_s = addr_s.split(":")
            labels[name] = (int(bank_s, 16) << 16) | int(off_s, 16)
    return rom_path.read_bytes(), labels


class MirrorLightRig(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.vram = bytearray(0x10000)  # 64 KiB (word addresses $0000..$7FFF)
        self.ppu_vmain = 0x80
        self.ppu_vmaddr = 0
        self.dma0 = {r: 0 for r in range(6)}  # 4300..4305
        self.dma_count = 0
        self.stubs = {
            STUB_OAM_ALLOC_A: "OAM_AllocateFromRegionA",
            STUB_NMI_TRY_SPEND: "NmiArbiter_TrySpend",
            STUB_NMI_TRY_SPEND | 0x800000: "NmiArbiter_TrySpend",
        }

    def read(self, a: int) -> int:
        if a in self.stubs:
            return 0x6B  # RTL
        # Test WRAM helpers in $7EC000..$7FFFFF map straight into 128 KB RAM + 64 KB $7F mirror
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if bank == 0x7E:
            return self.ram[lo]
        if bank == 0x7F:
            return self.ram[0x10000 + lo] if lo < 0x10000 else 0
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return self.ram[lo]
        if a & 0x8000:
            pc = ((a >> 16) & 0x7F) * 0x8000 + (a & 0x7FFF)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, a: int, v: int) -> None:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if bank == 0x7E:
            self.ram[lo] = v & 0xFF
            return
        if bank == 0x7F:
            if lo < 0x10000:
                self.ram[0x10000 + lo] = v & 0xFF
            return
        if (bank & 0x7F) < 0x40:
            if lo < 0x2000:
                self.ram[lo] = v & 0xFF
                return
            if lo == 0x2115:
                self.ppu_vmain = v & 0xFF
                return
            if lo == 0x2116:
                self.ppu_vmaddr = (self.ppu_vmaddr & 0xFF00) | (v & 0xFF)
                return
            if lo == 0x2117:
                self.ppu_vmaddr = (self.ppu_vmaddr & 0x00FF) | ((v & 0xFF) << 8)
                return
            if 0x4300 <= lo <= 0x4305:
                self.dma0[lo - 0x4300] = v & 0xFF
                return
            if lo == 0x420B and (v & 0x01):
                self._exec_dma0()
                return
            if 0x4340 <= lo <= 0x4344:
                self.writes.append((a, v & 0xFF))
                return
        self.bad_writes.append((a, v & 0xFF))

    def _exec_dma0(self) -> None:
        src = (self.dma0[4] << 16) | (self.dma0[3] << 8) | self.dma0[2]
        size = ((self.dma0[5] & 0xFF) << 8)  # set properly below
        size = ((self.dma0[5] << 8) | self.dma0[4]) if False else 0
        size = ((self.dma0_size_hi if hasattr(self, "dma0_size_hi") else 0))
        # Read from captured registers 4305/4306! Let's read 4305 low and 4306 high directly:
        return

    def read16(self, a: int) -> int:
        return self.read(a) | (self.read(a + 1) << 8)

    def write16(self, a: int, v: int) -> None:
        self.write(a, v & 0xFF)
        self.write(a + 1, (v >> 8) & 0xFF)

    def vram_word(self, word_addr: int) -> int:
        b = (word_addr & 0x7FFF) * 2
        return self.vram[b] | (self.vram[b + 1] << 8)

    def vram_slice(self, word_addr: int, byte_len: int) -> bytes:
        b = (word_addr & 0x7FFF) * 2
        return bytes(self.vram[b:b + byte_len])


class PpuMirrorRig(MirrorLightRig):
    """Tracks full DMA0 $4300..$4306 registers accurately into 64 KiB VRAM."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.dma0_regs = {r: 0 for r in range(7)}
        self.dma_bytes_total = 0
        self.last_steps = 0
        self.oam_alloc_calls = 0
        self.tryspend_calls: list[int] = []
        self.tryspend_deny = False

    def write(self, a: int, v: int) -> None:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if (bank & 0x7F) < 0x40:
            if 0x4300 <= lo <= 0x4306:
                self.dma0_regs[lo - 0x4300] = v & 0xFF
                return
            if lo == 0x420B and (v & 0x01):
                src = (self.dma0_regs[4] << 16) | (self.dma0_regs[3] << 8) | self.dma0_regs[2]
                size = (self.dma0_regs[6] << 8) | self.dma0_regs[5]
                if size == 0:
                    size = 0x10000
                fixed = bool(self.dma0_regs[0] & 0x08)
                vaddr = self.ppu_vmaddr & 0x7FFF
                for i in range(0, size, 2):
                    lo_b = self.read(src if fixed else src + i)
                    hi_b = self.read(src if fixed else src + i + 1)
                    bpos = (vaddr & 0x7FFF) * 2
                    self.vram[bpos] = lo_b
                    self.vram[bpos + 1] = hi_b
                    vaddr = (vaddr + 1) & 0x7FFF
                self.dma_count += 1
                self.dma_bytes_total += size
                return
        super().write(a, v)

    def stub(self, name: str) -> None:
        if name == "OAM_AllocateFromRegionA":
            self.oam_alloc_calls += 1
            self.write16(0x90, 0x0800)
            self.write16(0x92, 0x0A00)
        elif name == "NmiArbiter_TrySpend":
            self.tryspend_calls.append(self.cpu.a & 0xFFFF)
            self.cpu.c = bool(self.tryspend_deny)

    def run_proc(self, label: str, *, a: int = 0, x: int = 0, y: int = 0, m8: bool = True, x8: bool = True, db: int = 0x7E) -> Cpu:
        entry = self.labels[label] & 0xFFFFFF
        done_addr = self.labels[f"{label}_Done"] & 0xFFFFFF
        self.cpu.k = (entry >> 16) & 0xFF
        self.cpu.pc = entry & 0xFFFF
        self.cpu.a = a & 0xFFFF
        self.cpu.x = x & 0xFFFF
        self.cpu.y = y & 0xFFFF
        self.cpu.mf = m8
        self.cpu.xf = x8
        self.cpu.db = db
        self.cpu.dp = 0
        self.cpu.sp = 0x01FF
        self.cpu.e = False
        self.cpu.stopped = False
        steps = 0
        while steps < 250000:
            pc24 = ((self.cpu.k & 0xFF) << 16) | (self.cpu.pc & 0xFFFF)
            if pc24 == done_addr:
                self.last_steps = steps
                return self.cpu
            if pc24 in self.stubs:
                self.stub(self.stubs[pc24])
            self.lib.cpu_runOpcode(self.p)
            steps += 1
        pc24 = ((self.cpu.k & 0xFF) << 16) | (self.cpu.pc & 0xFFFF)
        raise AssertionError(f"{label} did not stop within {steps} opcodes (pc=${pc24:06X}, sp=${self.cpu.sp:04X})")

    def step_nmi_stages(self, max_frames: int = 20) -> int:
        ran = 0
        for _ in range(max_frames):
            stage = self.read(self.labels["MirrorLight_NmiStage"])
            if stage == 0 or (stage & 0x80):
                break
            self.run_proc("Test_InvokeNmiUpload", m8=True, x8=False, db=0x00)
            ran += 1
        return ran


def _pack_room_entry(
    room_id: int,
    *,
    mode: int = 1,
    solved_bit: int = 1,
    source_kind: int = 0,
    shaft_layer: int = 0,
    pool_tx: int = 0,
    pool_ty: int = 0,
    src_tx: int = 0,
    src_ty: int = 0,
    rec_x: int = 0x100,
    rec_y: int = 0x100,
    pool_xmin: int = 0x100,
    pool_xmax: int = 0x120,
    pool_ymin_div2: int = 0x80,
    pool_ymax_div2: int = 0x90,
    gate_kind: int = 0,
    gate_param: int = 0,
    gate_mask: int = 0,
) -> bytes:
    b = bytearray(32)
    b[0:2] = room_id.to_bytes(2, "little")
    b[2] = mode
    b[3] = solved_bit
    b[4] = source_kind
    b[5] = shaft_layer
    b[6] = pool_tx
    b[7] = pool_ty
    b[8] = src_tx
    b[9] = src_ty
    b[10:12] = rec_x.to_bytes(2, "little")
    b[12:14] = rec_y.to_bytes(2, "little")
    b[14:16] = pool_xmin.to_bytes(2, "little")
    b[16:18] = pool_xmax.to_bytes(2, "little")
    b[18] = pool_ymin_div2
    b[19] = pool_ymax_div2
    b[20] = gate_kind
    b[21:23] = gate_param.to_bytes(2, "little")
    b[23:25] = gate_mask.to_bytes(2, "little")
    return bytes(b)


class MirrorShieldLightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="oos_ml_test_"))
        cls.base_rom, cls.labels = _assemble(cls.tmp)
        cls.lib = load_lakesnes_lib()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _new_rig(self, rom: bytes | None = None) -> PpuMirrorRig:
        return PpuMirrorRig(self.lib, rom or self.base_rom, self.labels)

    def _seed_bg1_room_state(self, rig: PpuMirrorRig, room_id: int, *, link_x: int, link_y: int, ee: int = 0) -> None:
        rig.write(0x10, 0x07)  # Dungeon gameplay
        rig.write(0x11, 0x00)
        rig.write(0x1B, 0x01)  # Indoors
        rig.write16(0xA0, room_id)
        rig.write(0xEE, ee)
        rig.write16(0x22, link_x)
        rig.write16(0x20, link_y)
        rig.write(0x2F, 0x06)  # Facing East
        rig.write(0x5D, 0x00)  # Grounded
        rig.write(0x3C, 0x00)  # Not swinging sword
        rig.write(0x7EF35A, 3) # Mirror Shield
        rig.write(0x7E02B2, 0) # Human form
        # Camera covering link cleanly
        rig.write16(0xE2, max(0, link_x - 80))
        rig.write16(0xE8, max(0, link_y - 80))
        # Seed $7EBD40..$7EBDBF sentinel (GFX_ITEMGET must NEVER be touched)
        for i in range(0x80):
            rig.write(0x7EBD40 + i, 0xA5)

    def test_01_room_table_32b_and_quad_top_cross_quadrant_vram(self) -> None:
        """$0090 quad_top=32 & $0092 quad_top=0 populate BG1 across tx=31->32 and match VRAM bit-for-bit."""
        rig = self._new_rig()
        self._seed_bg1_room_state(rig, 0x0090, link_x=0x0170, link_y=0x0170)

        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(self.labels["MirrorLight_Mode"]), 1)
        self.assertEqual(rig.read(self.labels["MirrorLight_QuadTop"]), 32)
        self.assertEqual(rig.read(self.labels["MirrorLight_SourceLit"]), 1)

        ran = rig.step_nmi_stages(20)
        self.assertEqual(ran, 17)  # Stage 1 tiles + 16x512B direct BG1 quarter-quadrants ($02..$07,$09..$12)
        self.assertEqual(rig.read(self.labels["MirrorLight_NmiStage"]), 0x80)

        # Cross-quadrant seam at row 32 (quad_top): tx=31 is SW quad ($1800), tx=32..35 is SE quad ($1C00)!
        self.assertEqual(rig.vram_word(0x1800 + 31), 0x1D32)  # !ML_DL at tx=31, ty=32
        self.assertEqual(rig.vram_word(0x1C00 + 0), 0x1D33)   # !ML_B1 at tx=32, ty=32
        self.assertEqual(rig.vram_word(0x1C00 + 1), 0x1D34)   # !ML_CR at tx=33, ty=32
        self.assertEqual(rig.vram_word(0x1C00 + 2), 0x1D35)   # !ML_B2 at tx=34, ty=32
        self.assertEqual(rig.vram_word(0x1C00 + 3), 0x1D3B)   # !ML_DR at tx=35, ty=32

        # Verify ALL 4096 cells of VRAM $1000..$1FFF match WRAM $7E4000..$7E5FFF bit-for-bit!
        for row in range(64):
            for col in range(64):
                wram_word = rig.read16(0x7E4000 + row * 128 + col * 2)
                quad = (0x0400 if col >= 32 else 0) | (0x0800 if row >= 32 else 0)
                vaddr = 0x1000 + quad + (row & 31) * 32 + (col & 31)
                self.assertEqual(rig.vram_word(vaddr), wram_word, f"mismatch at ({col},{row})")

        # Verify $0092 (quad_top=0) crosses tx=31->32 between NW ($1000) and NE ($1400)
        rig2 = self._new_rig()
        self._seed_bg1_room_state(rig2, 0x0092, link_x=0x0174, link_y=0x00B4)
        rig2.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig2.read(self.labels["MirrorLight_QuadTop"]), 0)
        self.assertEqual(rig2.step_nmi_stages(20), 17)
        # At row 7: col_base = 46 - (22 - 7) = 31 -> !ML_DL in NW ($1000), rest in NE ($1400)!
        self.assertEqual(rig2.vram_word(0x1000 + 7 * 32 + 31), 0x1D32)
        self.assertEqual(rig2.vram_word(0x1400 + 7 * 32 + 0), 0x1D3D)

    def test_02_gfx_itemget_isolation_static_obj_vram_and_stage8_restore(self) -> None:
        """Zero writes to $7EBD40..$7EBDBF; custom OBJ uploaded to $4FA0/$4DF0 and restored on leave."""
        rig = self._new_rig()
        self._seed_bg1_room_state(rig, 0x0090, link_x=0x0170, link_y=0x0170)

        rig.run_proc("Test_InvokeFrameTick")
        rig.step_nmi_stages(20)

        # $7EBD40..$7EBDBF untouched!
        for i in range(0x80):
            self.assertEqual(rig.read(0x7EBD40 + i), 0xA5)

        # Custom OBJ tiles reside in $4FA0..$4FDF (128 B) and $4DF0..$4DFF (32 B)
        obj_pc = ((self.labels["MirrorLight_ObjGfx4bpp"] >> 16) & 0x7F) * 0x8000 + (self.labels["MirrorLight_ObjGfx4bpp"] & 0x7FFF)
        spk_pc = ((self.labels["MirrorLight_SparkleGfx4bpp"] >> 16) & 0x7F) * 0x8000 + (self.labels["MirrorLight_SparkleGfx4bpp"] & 0x7FFF)
        van_pc = ((self.labels["MirrorLight_VanillaObjRestore"] >> 16) & 0x7F) * 0x8000 + (self.labels["MirrorLight_VanillaObjRestore"] & 0x7FFF)
        self.assertEqual(rig.vram_slice(0x4FA0, 128), self.base_rom[obj_pc:obj_pc + 128])
        self.assertEqual(rig.vram_slice(0x4DF0, 32), self.base_rom[spk_pc:spk_pc + 32])

        # RenderOam uses relocated tiles $FC/$FA/$FD (NEVER $24/$25/$34/$35/$8D)
        rig.run_proc("Test_InvokeRenderOam", db=0x0D)
        oam_tiles = [rig.read(0x0800 + s * 4 + 2) for s in range(36) if rig.read(0x0800 + s * 4 + 1) != 0xF0]
        self.assertIn(0xFC, oam_tiles)
        self.assertIn(0xFA, oam_tiles)
        self.assertIn(0xFD, oam_tiles)
        for forbidden in (0x24, 0x25, 0x34, 0x35, 0x8D):
            self.assertNotIn(forbidden, oam_tiles)

        # Leaving to Overworld ($10 = $09) arms Stage 8 and restores exact GFX_7A vanilla OBJ bytes
        rig.write(0x10, 0x09)
        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(self.labels["MirrorLight_NmiStage"]), 0x08)
        self.assertEqual(rig.step_nmi_stages(5), 1)
        self.assertEqual(rig.read(self.labels["MirrorLight_ObjUploaded"]), 0)
        self.assertEqual(rig.vram_slice(0x4FA0, 128), self.base_rom[van_pc:van_pc + 128])
        self.assertEqual(rig.vram_slice(0x4DF0, 32), self.base_rom[van_pc + 128:van_pc + 160])

    def test_03_blind_north_wall_window_and_gates_and_16bit_table_stride(self) -> None:
        """32B RoomTable past index 8 (>256B), NorthWallWindow45/Vert, and gate_kind 1..4 + live 0->1 flood."""
        extra_asm = "\n".join(
            [
                f"  dw ${0x0080 + i:04X} : db $01, $01, $00, $00, 45, 46, 0, 0 : dw $01B0, $0178, $0164, $018C : db $B6, $CA, $00 : dw $0000, $0000 : fillbyte $00 : fill 7"
                for i in range(6)  # +6 entries -> indices 4..9; entries 10..12 start well past 256B!
            ]
            + [
                # Index 10 ($00B0, offset 320): NorthWallWindow45 gated by Bomb Wall ($0400|$068C & $0080, gate_kind=2)
                "  dw $00B0 : db $01, $10, $01, $02, 16, 18, 6, 8 : dw $0120, $0098, $0078, $00A8 : db $44, $58, $02 : dw $0000, $0080 : fillbyte $00 : fill 7",
                # Index 11 ($00B1, offset 352): NorthWallWindowVert gated by LinkedRoomSram ($0090 & $0400, gate_kind=4)
                "  dw $00B1 : db $01, $20, $02, $00, 12, 18, 12, 7 : dw $00B0, $0098, $0058, $0080 : db $44, $58, $04 : dw $0090, $0400 : fillbyte $00 : fill 7",
                # Index 12 ($00B2, offset 384): Case 2 gated by Room0403 ($0040, gate_kind=1)
                "  dw $00B2 : db $02, $40, $00, $00, 12, 18, 0, 0 : dw $00B0, $0098, $0058, $0080 : db $44, $58, $01 : dw $0000, $0040 : fillbyte $00 : fill 7",
                "  dw $FFFF",
            ]
        )
        src_orig = (ROOT / "Dungeons" / "mirror_shield_light.asm").read_text(encoding="utf-8")
        # Replace the RoomTable terminator dw $FFFF with our extra entries + dw $FFFF
        rt_pos = src_orig.index("MirrorLight_RoomTable:")
        term_pos = src_orig.index("dw $FFFF", rt_pos)
        ext_src = src_orig[:term_pos] + extra_asm + src_orig[term_pos + len("dw $FFFF"):]
        ext_dir = Path(tempfile.mkdtemp(prefix="oos_ml_ext_"))
        try:
            ext_asm_file = ext_dir / "mirror_shield_light_ext.asm"
            ext_asm_file.write_text(ext_src, encoding="utf-8")
            ext_rom = bytearray(0x400000)
            rom_path = ext_dir / "fixture.sfc"
            rom_path.write_bytes(ext_rom)
            asm = ext_dir / "fixture.asm"
            asm.write_text(
                f"""lorom
Nmi_CustomDmaUsed = $7F5F90
NmiArbiter_TrySpend = $68FE00
!NMI_ARBITER_DEFINED = 1
Lens_Active = $7F5FE2
Tempest_State = $7F5FD1
!COL21_ITEMS_DEFINED = 1
incsrc "{ext_asm_file}"
org $2B8000
Test_InvokeFrameTick:
  JSL MirrorLight_FrameTick
Test_InvokeFrameTick_Done:
  NOP
Test_InvokeNmiUpload:
  JSL MirrorLight_NmiUpload
Test_InvokeNmiUpload_Done:
  NOP
""",
                encoding="utf-8",
            )
            out_sym = ext_dir / "fixture.sym"
            asar = shutil.which("asar") or "asar"
            res = subprocess.run([asar, "--no-title-check", f"--symbols-path={out_sym}", "--symbols=wla", str(asm), str(rom_path)], capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, res.stderr)
            ext_labels: dict[str, int] = {}
            in_labels = False
            for line in out_sym.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if s == "[labels]":
                    in_labels = True
                    continue
                if s.startswith("["):
                    in_labels = False
                    continue
                if in_labels and s:
                    addr_s, name = s.split(None, 1)
                    b_s, o_s = addr_s.split(":")
                    ext_labels[name] = (int(b_s, 16) << 16) | int(o_s, 16)
            rom_bytes = rom_path.read_bytes()
        finally:
            shutil.rmtree(ext_dir, ignore_errors=True)

        rig = PpuMirrorRig(self.lib, rom_bytes, ext_labels)
        rig.write(0x10, 0x07); rig.write(0x11, 0x00); rig.write(0x1B, 0x01)
        rig.write16(0xA0, 0x00B0); rig.write(0xEE, 1)
        rig.write16(0x22, 0x0080); rig.write16(0x20, 0x0090); rig.write(0x2F, 0x06)
        rig.write(0x7EF35A, 3); rig.write(0x7E02B2, 0)
        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(ext_labels["MirrorLight_RoomIdx"]), 10)
        self.assertEqual(rig.read(ext_labels["MirrorLight_SourceLit"]), 0)
        self.assertEqual(rig.read(ext_labels["MirrorLight_Active"]), 0)
        self.assertEqual(rig.step_nmi_stages(20), 17)
        self.assertEqual(rig.vram_word(0x1000 + 8 * 32 + 6), 0x01E9)

        # Bomb wall blows open ($0400 |= $0080): SourceLit flips 0->1, diagonal shaft starts strictly at src_ty=8 (row 7 stays blank!)
        # Regression check (RoomIdx=10, PopulateBg1Buffer -> .gate_unchanged): seed Entry 1's solved bit ($02)
        # while Entry 10 ($00B0, solved_bit=$10) is UNSOLVED and $0468=1; X must be re-derived cleanly so
        # PopulateBg1Buffer's clobbered X=$0020 never falsely opens Entry 10's shutter!
        rig.write(ext_labels["MirrorLight_SolvedMask"], 0x02)
        rig.write16(0x0468, 1)
        rig.write16(0x0400, 0x0080)
        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(ext_labels["MirrorLight_SourceLit"]), 1)
        self.assertEqual(rig.read(ext_labels["MirrorLight_Active"]), 1)  # shaft_layer=2 accepts $EE=1
        self.assertEqual(rig.read(ext_labels["MirrorLight_NmiStage"]), 2)
        self.assertEqual(rig.read16(0x0468), 1, "clobbered X after PopulateBg1Buffer must NOT falsely open unsolved Entry 10 shutter")
        # Now mark Entry 10's own solved_bit ($10) and confirm .gate_unchanged re-opens $0468=1 -> 0 cleanly (>256B X16)!
        rig.write(ext_labels["MirrorLight_SolvedMask"], 0x12)
        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read16(0x0468), 0, "solved Entry 10 (>256B table offset) must re-open closed shutter after intraroom scroll")
        rig.write(0x11, 0x00)
        self.assertEqual(rig.step_nmi_stages(20), 16)  # 16x512B quarter-quadrants ($02..$07,$09..$12)
        self.assertEqual(rig.vram_word(0x1000 + 7 * 32 + 5), 0x01E9)   # row 7 above Blind window blank!
        self.assertEqual(rig.vram_word(0x1000 + 8 * 32 + 6), 0x1D32)   # !ML_DL starts at (src_tx=6, src_ty=8)

        # Entry 11 ($00B1): LinkedRoomSram $0090 bit $0400 & vertical Blind column
        rig2 = PpuMirrorRig(self.lib, rom_bytes, ext_labels)
        rig2.write(0x10, 0x07); rig2.write(0x11, 0x00); rig2.write(0x1B, 0x01)
        rig2.write16(0xA0, 0x00B1); rig2.write(0xEE, 0)
        rig2.write16(0x22, 0x0060); rig2.write16(0x20, 0x0090); rig2.write(0x2F, 0x06)
        rig2.write(0x7EF35A, 3); rig2.write(0x7E02B2, 0)
        rig2.write16(0x7EF000 + 0x0090 * 2, 0x0400)
        rig2.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig2.read(ext_labels["MirrorLight_RoomIdx"]), 11)
        self.assertEqual(rig2.read(ext_labels["MirrorLight_SourceLit"]), 1)
        self.assertEqual(rig2.step_nmi_stages(20), 17)
        self.assertEqual(rig2.vram_word(0x1000 + 6 * 32 + 12), 0x01E9)  # row 6 above src_ty=7 blank
        self.assertEqual(rig2.vram_word(0x1000 + 7 * 32 + 12), 0x1D39)  # !ML_LW vertical shaft
        self.assertEqual(rig2.vram_word(0x1000 + 7 * 32 + 13), 0x1D3A)  # !ML_PC
        self.assertEqual(rig2.vram_word(0x1000 + 7 * 32 + 15), 0x5D39)  # !ML_RE

        # Entry 12 ($00B2): Room0403 bit $0040 gate
        rig3 = PpuMirrorRig(self.lib, rom_bytes, ext_labels)
        rig3.write(0x10, 0x07); rig3.write(0x11, 0x00); rig3.write(0x1B, 0x01)
        rig3.write16(0xA0, 0x00B2); rig3.write(0xEE, 0)
        rig3.write(0x0403, 0x00)
        rig3.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig3.read(ext_labels["MirrorLight_RoomIdx"]), 12)
        self.assertEqual(rig3.read(ext_labels["MirrorLight_SourceLit"]), 0)
        rig3.write(0x0403, 0x40)
        rig3.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig3.read(ext_labels["MirrorLight_SourceLit"]), 1)

    def test_04_ee_dual_tier_colmap_and_layer_pool_gating(self) -> None:
        """IsCellBlocked switches $7F2000 vs $7F3000 per $EE; TickRaycast enforces shaft_layer."""
        rig = self._new_rig()
        self._seed_bg1_room_state(rig, 0x0090, link_x=0x0170, link_y=0x0170, ee=0)
        # Cell at (320, 320) -> tile_idx = ((320&0x1F8)<<3)|((320&0x1F8)>>3) = (40<<6)|40 = 2600
        tile_idx = ((320 & 0x1F8) << 3) | ((320 & 0x1F8) >> 3)
        rig.write(0x7F2000 + tile_idx, 0x01)  # solid on COLMAPA ($EE=0)
        rig.write(0x7F3000 + tile_idx, 0x00)  # passable on COLMAPB ($EE=1)
        rig.write16(0x04, 320)
        rig.write16(0x06, 320)

        rig.write(0xEE, 0)
        cpu = rig.run_proc("Test_InvokeIsCellBlocked")
        self.assertTrue(cpu.c)

        rig.write(0xEE, 1)
        cpu = rig.run_proc("Test_InvokeIsCellBlocked")
        self.assertFalse(cpu.c)

        # Also test shaft_layer=0 pool gating on $0090: $EE=1 standing on pool must NOT ignite shield!
        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(self.labels["MirrorLight_Active"]), 0)
        rig.write(0xEE, 0)
        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(self.labels["MirrorLight_Active"]), 1)

    def test_05_persistent_room_flag_sync_on_0091_reentry_and_reload(self) -> None:
        """Solving $0091 persists $7EF000,X bit $0400, re-opens shutter on re-entry, and syncs on reload."""
        rig = self._new_rig()
        # Stand at (372, 368), facing East toward receptor ($01B0, $0178), clear floor path
        self._seed_bg1_room_state(rig, 0x0091, link_x=0x016C, link_y=0x016C, ee=0)
        rig.write16(0x0468, 0x0001)  # closed East shutter
        rig.write(0xAE, 0x00)
        rig.write(0xAF, 0x24)        # RoomTag1 SomariaSocketDoor

        for _ in range(24):
            rig.run_proc("Test_InvokeFrameTick")

        self.assertEqual(rig.read(self.labels["MirrorLight_SolvedMask"]) & 0x02, 0x02)
        self.assertTrue(rig.read(0x0403) & 0x40)
        self.assertTrue(rig.read16(0x7EF000 + 0x0091 * 2) & 0x0400)
        self.assertEqual(rig.read16(0x0468), 0x0000)
        self.assertEqual(rig.read(0xAF), 0x00)
        self.assertEqual(rig.read(0x11), 0x05)

        # Leave room and re-enter $0091 with vanilla header reset ($0468=1, $AF=$24, $0403=0)
        rig.write(0x11, 0x00)
        rig.write16(0xA0, 0x0092)
        rig.run_proc("Test_InvokeFrameTick")

        rig.write16(0xA0, 0x0091)
        rig.write16(0x0468, 0x0001)
        rig.write(0xAF, 0x24)
        rig.write(0x0403, 0x00)
        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(self.labels["MirrorLight_SolvedMask"]) & 0x02, 0x02)
        self.assertEqual(rig.read16(0x0468), 0x0000)
        self.assertEqual(rig.read(0x11), 0x05)

        # Simulate reloading a save where $0091 was NOT solved ($7EF000+$122 = 0): SolvedMask bit clears!
        rig.write(0x11, 0x00)
        rig.write16(0xA0, 0x0092)
        rig.run_proc("Test_InvokeFrameTick")
        rig.write16(0x7EF000 + 0x0091 * 2, 0x0000)
        rig.write16(0xA0, 0x0091)
        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(self.labels["MirrorLight_SolvedMask"]) & 0x02, 0x00)

    def test_06_case2_tempest_guard_tall_height_and_ppu_restore(self) -> None:
        """Case 2 supports >96 px height without overflow, guards Tempest_State, and restores $98..$9E."""
        rig = self._new_rig()
        # Seed pre-Case-2 PPU mirror regs $98/$99/$9A/$9C/$9D/$9E
        saved_orig = {0x98: 0x05, 0x99: 0x12, 0x9A: 0x41, 0x9C: 0x21, 0x9D: 0x42, 0x9E: 0x83}
        for k, v in saved_orig.items():
            rig.write(k, v)
        rig.write(0x00, 0x20)  # top_left_x
        rig.write(0x01, 0x24)  # width
        rig.write(0x02, 0x10)  # top_y = 16
        rig.write(0x03, 110)   # height = 110 (>96!)

        rig.run_proc("Test_InvokeApplyCase2")
        self.assertEqual(rig.read(self.labels["MirrorLight_HdmaActive"]), 1)
        self.assertTrue(rig.read(0x9B) & 0x10)
        # Header: 3 B (16, FF, 00), body header: $80|110 = $EE, then 110*2=220 B, footer: 01, FF, 00, 00
        tbl = self.labels["MirrorLight_HdmaTable"]
        self.assertEqual(rig.read(tbl + 0), 16)
        self.assertEqual(rig.read(tbl + 3), 0x80 | 110)
        tail = 3 + 1 + 110 * 2
        self.assertEqual([rig.read(tbl + tail + i) for i in range(4)], [0x01, 0xFF, 0x00, 0x00])

        # Tempest_State = 1 aborts Case 2 cleanly and restores $98/$99/$9A/$9C/$9D/$9E!
        rig.write(self.labels["Tempest_State"], 1)
        rig.run_proc("Test_InvokeApplyCase2")
        self.assertEqual(rig.read(self.labels["MirrorLight_HdmaActive"]), 0)
        self.assertFalse(rig.read(0x9B) & 0x10)
        for k, v in saved_orig.items():
            self.assertEqual(rig.read(k), v, f"PPU shadow ${k:02X} was not restored")

    def test_07_gust_jar_nmi_active_chains_mirror_light(self) -> None:
        """Items/gust_jar.asm .active branch chains MirrorLight_NmiUpload so Gust Jar never starves D8."""
        src = (ROOT / "Items" / "gust_jar.asm").read_text(encoding="utf-8")
        idx_nmi = src.index("GustJar_NmiUpload:")
        idx_active = src.index(".active", idx_nmi)
        idx_ret = src.index("PortalRod_NmiUpload", idx_active)
        self.assertIn("MirrorLight_NmiUpload", src[idx_active:idx_ret])

    def test_08_enclosed_1f_mode1_receptors_0093_case3_and_parallax_clear(self) -> None:
        """$0090-$0092 use Mode $01 with reachable $0178/$00B8 receptors, clear ElevFlag_ParallaxSky, gate TS/CGADSUB on NmiStage==$80, and keep $0093 Case 3."""
        # 1) $0090: Mode 1, clears ElevFlag_ParallaxSky ($20) while preserving $04, keeps TS=$00/CGADSUB=$20 until NmiStage==$80 (zero white flash), then arms Case 1 PPU.
        rig = self._new_rig()
        self._seed_bg1_room_state(rig, 0x0090, link_x=0x016C, link_y=0x016C, ee=0)
        rig.write(0x7F5FB3, 0x24)  # ElevFlag_ParallaxSky ($20) | ElevFlag_AscentPending ($04)
        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(self.labels["MirrorLight_Mode"]), 1)
        self.assertEqual(rig.read(0x7F5FB3), 0x04)  # ParallaxSky cleared, AscentPending preserved
        self.assertEqual(rig.read(0x1C), 0x16)
        self.assertEqual(rig.read(0x1D), 0x00, "TS must stay 0 before BG1 VRAM finishes streaming (no white flash)")
        self.assertEqual(rig.read(0x9A), 0x20, "CGADSUB must stay $20 before NmiStage==$80")
        self.assertEqual(rig.step_nmi_stages(20), 17)
        self.assertEqual(rig.read(self.labels["MirrorLight_NmiStage"]), 0x80)
        for _ in range(23):
            rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(0x1C), 0x16)
        self.assertEqual(rig.read(0x1D), 0x01)
        self.assertEqual(rig.read(0x99), 0x02)
        self.assertEqual(rig.read(0x9A), 0x22)
        self.assertEqual(rig.read(self.labels["MirrorLight_HitKind"]), 2)
        self.assertEqual(rig.read(self.labels["MirrorLight_SolvedMask"]) & 0x01, 0x01)
        self.assertEqual(rig.read16(self.labels["MirrorLight_EndXLo"]), 0x01B0)
        self.assertEqual(rig.read16(self.labels["MirrorLight_EndYLo"]), 0x0178)

        # 2) $0092: Mode 1, sun-pool West hits ($0138, $00B8) cleanly below SW torch.
        rig2 = self._new_rig()
        self._seed_bg1_room_state(rig2, 0x0092, link_x=0x0174, link_y=0x00AC, ee=0)
        rig2.write(0x2F, 0x04)  # Facing West
        for _ in range(24):
            rig2.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig2.read(self.labels["MirrorLight_Mode"]), 1)
        self.assertEqual(rig2.read(self.labels["MirrorLight_HitKind"]), 2)
        self.assertEqual(rig2.read(self.labels["MirrorLight_SolvedMask"]) & 0x04, 0x04)
        self.assertEqual(rig2.read16(self.labels["MirrorLight_EndXLo"]), 0x0138)
        self.assertEqual(rig2.read16(self.labels["MirrorLight_EndYLo"]), 0x00B8)

        # 3) $0093: remains Mode 3 (Case 3 Open-Sky OAM Sun-Crystal), leaves CGADSUB=$20 & ElevFlag_ParallaxSky untouched.
        rig3 = self._new_rig()
        self._seed_bg1_room_state(rig3, 0x0093, link_x=0x00EC, link_y=0x008C, ee=0)
        rig3.write(0x99, 0x02)
        rig3.write(0x9A, 0x20)
        rig3.write(0x7F5FB3, 0x20)  # ElevFlag_ParallaxSky
        rig3.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig3.read(self.labels["MirrorLight_Mode"]), 3)
        self.assertEqual(rig3.step_nmi_stages(10), 1)  # Stage 1 OBJ only -> $80 (no BG1 clear Stages 2..$0A)
        self.assertEqual(rig3.read(self.labels["MirrorLight_NmiStage"]), 0x80)
        self.assertEqual(rig3.read(0x99), 0x02)
        self.assertEqual(rig3.read(0x9A), 0x20)
        self.assertEqual(rig3.read(0x7F5FB3), 0x20)

    def test_09_transition_oam_guard_left_clip_intra_scroll_and_vblank_budget(self) -> None:
        """RenderOam suppresses inter-room OAM, clips left-edge X<8 without wrapping, intra-scroll keeps NmiStage==$80, and every NMI stage fits VBlank."""
        rig = self._new_rig()
        self._seed_bg1_room_state(rig, 0x0090, link_x=0x0170, link_y=0x0170)
        rig.run_proc("Test_InvokeFrameTick")

        # 1. VBlank budget: every single NMI stage must run <= 512 DMA bytes and < 350 CPU opcodes (0 scanline overrun!)
        stages_run = 0
        while True:
            st = rig.read(self.labels["MirrorLight_NmiStage"])
            if st == 0 or (st & 0x80):
                break
            prev_bytes = rig.dma_bytes_total
            rig.run_proc("Test_InvokeNmiUpload", m8=True, x8=False, db=0x00)
            stage_bytes = rig.dma_bytes_total - prev_bytes
            self.assertLessEqual(stage_bytes, 512, f"NMI stage ${st:02X} exceeded 512 B DMA ({stage_bytes} B)")
            self.assertLess(rig.last_steps, 350, f"NMI stage ${st:02X} exceeded 350 CPU opcodes ({rig.last_steps})")
            stages_run += 1
        self.assertEqual(stages_run, 17)
        self.assertEqual(rig.read(self.labels["MirrorLight_NmiStage"]), 0x80)

        # 2. Intra-room scroll ($11 == $01) preserves RoomLo/Hi & NmiStage == $80 (no redundant re-upload)
        rig.write(0x11, 0x01)
        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(self.labels["MirrorLight_RoomLo"]), 0x90)
        self.assertEqual(rig.read(self.labels["MirrorLight_NmiStage"]), 0x80)

        # 3. RenderOam runs on same-room submodules ($00, $01, $05, $16) and skips inter-room transitions ($02, $07, $14, $15)
        for sub in (0x02, 0x07, 0x14, 0x15):
            rig.write(0x11, sub)
            before = rig.oam_alloc_calls
            rig.run_proc("Test_InvokeRenderOam", db=0x0D)
            self.assertEqual(rig.oam_alloc_calls, before, f"RenderOam must not allocate OAM during submodule ${sub:02X}")

        for sub in (0x00, 0x01, 0x05, 0x16):
            rig.write(0x11, sub)
            before = rig.oam_alloc_calls
            rig.run_proc("Test_InvokeRenderOam", db=0x0D)
            self.assertEqual(rig.oam_alloc_calls, before + 1, f"RenderOam should draw on same-room submodule ${sub:02X}")

        # 4. Left-edge clip: receptor at $01B0 with cam_x=$01AC -> rec_sx=4 (<8); NW/SW must NOT wrap to X=252!
        rig.write(0x11, 0x01)
        rig.write16(0xE2, 0x01AC)
        rig.write16(0xE8, 0x0110)
        rig.run_proc("Test_InvokeRenderOam", db=0x0D)
        vis_xs = [rig.read(0x0800 + s * 4) for s in range(36) if rig.read(0x0800 + s * 4 + 1) != 0xF0]
        self.assertEqual(vis_xs, [4, 4], f"Only NE/SE should emit at X=4 when rec_sx=4 (no wrap to 252); got {vis_xs}")

    def test_10_nmi_arbiter_tryspend_grant_and_yield(self) -> None:
        """MirrorLight_NmiUpload requests 512 B from NmiArbiter_TrySpend, yields on deny (C=1), and runs on grant (C=0)."""
        rig = self._new_rig()
        self._seed_bg1_room_state(rig, 0x0090, link_x=0x0170, link_y=0x0170)
        rig.run_proc("Test_InvokeFrameTick")
        self.assertEqual(rig.read(self.labels["MirrorLight_NmiStage"]), 1)

        # Denied budget (C=1): yields before DMA and leaves NmiStage and Nmi_CustomDmaUsed untouched.
        rig.tryspend_deny = True
        rig.run_proc("Test_InvokeNmiUpload", m8=True, x8=False, db=0x00)
        self.assertEqual(rig.tryspend_calls, [512])
        self.assertEqual(rig.dma_count, 0)
        self.assertEqual(rig.read(0x7F5F90), 0)
        self.assertEqual(rig.read(self.labels["MirrorLight_NmiStage"]), 1)

        # Granted budget (C=0): marks Nmi_CustomDmaUsed, uploads Stage 1 tiles, and advances to Stage 2.
        rig.tryspend_deny = False
        rig.run_proc("Test_InvokeNmiUpload", m8=True, x8=False, db=0x00)
        self.assertEqual(rig.tryspend_calls, [512, 512])
        self.assertGreater(rig.dma_count, 0)
        self.assertEqual(rig.read(0x7F5F90), 1)
        self.assertEqual(rig.read(self.labels["MirrorLight_NmiStage"]), 2)


if __name__ == "__main__":
    unittest.main()
