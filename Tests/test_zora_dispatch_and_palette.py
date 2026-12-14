#!/usr/bin/env python3
"""Compiled 65816 tests for Sea Zora / Eon Zora Elder / LyraTempleZora fixes:
  1. Sprites/NPCs/zora.asm: SprSubtype != 0 (Eon Zora Elder) dispatches before
     WORLDFLAG check while preserving Room $0105 Princess and Room $009A Keeper.
  2. Sprites/NPCs/eon_zora_elder.asm: Surprised (%PlayAnimation(2,2,10)) and
     WithRod (%PlayAnimation(3,3,10)) stay within the 4-frame draw tables
     and emit exact 2/3-tile OAM entries without reading OOB.
  3. Sprites/NPCs/lyra_temple_zora.asm: LyraTempleZora_LoadPalettes routes all
     14 protector_head/body colors (SP3/SP4[1..7]) through
     LoadDayNightPaletteEffect with DB=$00 and refreshes on TimeState.Hours changes.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402


def find_lakesnes() -> Path:
    path = _cache_find_lakesnes(root=ROOT, required=True)
    assert path is not None
    return path


def find_asar() -> str:
    found = shutil.which("asar")
    if found:
        return found
    fallback = Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")
    if fallback.is_file():
        return str(fallback)
    raise RuntimeError("Could not locate asar binary")

PROTECTOR_HEAD = [0x0C63, 0x2525, 0x39E5, 0x46F0, 0x2F7D, 0x5B7D, 0x1ADF]
PROTECTOR_BODY = [0x0C63, 0x2525, 0x39E5, 0x46F0, 0x1970, 0x5B7D, 0x1ADF]


def _night_tint(color: int) -> int:
    """Synthetic deterministic dusk/night darken matching LoadDayNightPaletteEffect stub."""
    b = max(1, ((color >> 10) & 0x1F) - 4)
    g = max(1, ((color >> 5) & 0x1F) - 4)
    r = max(1, (color & 0x1F) - 4)
    return (b << 10) | (g << 5) | r


FIXTURE_ASM = r"""lorom
!LOG_DUNGEON = 0

macro SUB_CMP(floor, delta, mask)
  SEC : SBC.w #<delta> : BMI ?under
  CMP.w #<floor> : BCS ?ok
?under:
  LDA.w #<floor>
?ok:
  AND.w #<mask>
endmacro

macro sprite_log_begin(name, flag)
endmacro

macro sprite_log_end(name, flag)
endmacro

macro Set_Sprite_Properties(prep, main)
endmacro

macro PlayAnimation(frame_start, frame_end, frame_wait)
  LDA.w SprTimerB, X : BNE +
    LDA.w SprFrame, X : INC : STA.w SprFrame, X
                        CMP.b #<frame_end>+1 : BCC ++
      LDA.b #<frame_start> : STA.w SprFrame, X
    ++
    LDA.b #<frame_wait> : STA.w SprTimerB, X
  +
endmacro

macro ShowSolicitedMessage(message_id)
  LDY.b #(<message_id>)>>8
  LDA.b #<message_id>
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
endmacro

INDOORS      = $7E001B
OWSCR        = $7E008A
ROOM         = $7E00A0
WORLDFLAG    = $7E0FFF
Flippers     = $7EF356
Crystals     = $7EF37A
!Crystal_D4_ZoraTemple = $20
Pendants     = $7EF374
!Pendant_Wisdom  = $01
!Pendant_Power   = $02
!Pendant_Courage = $04
struct TimeState $7EE000
{
  .Hours: skip 1
}
endstruct

SprY         = $0D00
SprX         = $0D10
SprAction    = $0D80
SprFrame     = $0D90
SprMiscA     = $0DA0
SprMiscB     = $0DB0
SprTimerA    = $0DF0
SprTimerB    = $0E00
SprSubtype   = $0E30
SprNbrOAM    = $0E40
SprHealth    = $0E50
SprMiscE     = $0EB0
SprMiscG     = $0ED0
SprState     = $0DD0
Sword        = $7EF359

Sprite_CheckActive                  = $06E400
Sprite_PrepOamCoord                 = $06E416
Sprite_OAM_AllocateDeferToPlayer    = $06F864
Sprite_DrawShadow                   = $06DC54
Sprite_PlayerCantPassThrough        = $1EF4F3
Sprite_IsBelowPlayer                = $06EAE4
Sprite_IsToRightOfPlayer            = $06EAA0
Sprite_ShowSolicitedMessageIfPlayerFacing = $05E1A7
OAM_AllocateFromRegionA             = $0DBA80
Link_ReceiveItem                    = $0791B3

org $008781
JumpTableLocal:
{
  STY.b $03
  PLY
  STY.b $00
  REP #$30
  AND.w #$00FF
  ASL A
  TAY
  PLA
  STA.b $01
  INY
  LDA [$00], Y
  STA.b $00
  SEP #$30
  LDY.b $03
  JML [$0000]
}

org $05E1A7
  STA.w $1CF0 : STY.w $1CF1
  LDA.w $1FF9 : LSR : RTL ; carry set when the test accepts the talk
org $058008
  RTL
org $06F129
  LDA.w $1FF8 : LSR : RTL ; sprite contact


org $068000
  ; Sprite_CheckActive: sets C when $7E1FFD == 0 (active), clears C when non-zero
org $06E400
  LDA.l $7E1FFD : BNE +
  SEC : RTL
  + CLC : RTL

org $06E416
  PHP : REP #$20
  LDA.w #$0040 : STA.b $00
  LDA.w #$0050 : STA.b $02
  LDA.w #$0800 : STA.b $90
  LDA.w #$0A20 : STA.b $92
  STZ.b $0F
  PLP : RTL

org $06DC54
  RTL
org $06EAA0
  LDY.b #$00 : RTL
org $06EAE4
  LDY.b #$00 : RTL
org $06F864
  RTL
org $0791B3
  RTL
org $0791B4
KORL_GrantUnlock:
  RTL
org $0DBA80
  RTL
org $1EF4F3
  RTL

; Synthetic LoadDayNightPaletteEffect (M=16, X=16; expects DB=$00):
; Records entry DB at $7E1FFE, writes tinted color into $7EC300,X, returns tinted A.
org $1BEE00
LoadDayNightPaletteEffect:
{
  PHA
  PHB : SEP #$20
  PLA : STA.l $7E1FFE                 ; record caller DB
  REP #$20
  PLA                                 ; A = 16-bit BGR555 input
  PHA
  LDA.l TimeState.Hours : AND.w #$00FF
  CMP.w #$0012 : BCC .day             ; hours < 18 -> midday identity
    ; Apply deterministic channel decrement -4 per channel (clamped >= 1)
    LDA $01,S : AND.w #$7C00 : %SUB_CMP($0400, $1000, $7C00) : STA.l $7E1FF0
    LDA $01,S : AND.w #$03E0 : %SUB_CMP($0020, $0080, $03E0) : STA.l $7E1FF2
    LDA $01,S : AND.w #$001F : %SUB_CMP($0001, $0004, $001F)
    ORA.l $7E1FF0 : ORA.l $7E1FF2
    STA.l $7E1FF4
    PLA
    LDA.l $7E1FF4
    BRA .store
  .day
  PLA
  .store
  ; X holds target offset ($0162..$018E)
  STA.l $7EC300, X
  RTL
}

org $2C8000
D4Refuge_IsActor:
D4Zora_IsRescueActor:
  CLC : RTL
D4Refuge_Long:
D4Zora_Long:
  RTL

D4Zora_Palette_protector_head:
  dw $0C63, $2525, $39E5, $46F0, $2F7D, $5B7D, $1ADF
D4Zora_Palette_protector_body:
  dw $0C63, $2525, $39E5, $46F0, $1970, $5B7D, $1ADF

D4Zora_DrawEntries:
{
  STZ $09
  LDY.b #$00
  .next
  PHY
  LDY $09
  LDA [$06], Y : STA $0B
  INY : LDA [$06], Y : STA $0A
  INY : LDA [$06], Y : STA $04
  INY : LDA [$06], Y : STA $05
  INY : STY $09
  PLY
  STZ $0C
  LDA $0B : BPL + : DEC $0C : +
  REP #$20
  LDA $00 : CLC : ADC $0B : STA ($90), Y
  AND.w #$0100 : STA $0E
  SEP #$20
  INY
  LDA $0A : STA $0B : STZ $0C
  LDA $0A : BPL + : DEC $0C : +
  REP #$20
  LDA $02 : CLC : ADC $0B : STA ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC + : LDA.b #$F0 : STA ($90), Y : +
  INY : LDA $04 : STA ($90), Y
  INY : LDA $05 : STA ($90), Y
  PHY : TYA : LSR #2 : TAY : LDA.b #$02 : ORA $0F : STA ($92), Y : PLY
  INY
  DEC $0D : BNE .next
  PLX
  RTS
}

Sprite_ZoraPrincess_Draw:
  RTS
Sprite_ZoraPrincess_Main:
  RTS
Sprite_EonZora_Draw:
  RTS
Sprite_EonZora_Main:
  RTS

incsrc "eon_zora_elder.asm"
incsrc "zora.asm"
incsrc "lyra_temple_zora.asm"
"""


def _build_fixture(tmp_dir: Path) -> tuple[bytes, dict[str, int]]:
    rom_path = tmp_dir / "fixture.sfc"
    sym_path = tmp_dir / "fixture.sym"
    asm_path = tmp_dir / "fixture.asm"
    rom_path.write_bytes(bytearray(0x200000))

    fixed_asm = FIXTURE_ASM.replace(
        'incsrc "eon_zora_elder.asm"\nincsrc "zora.asm"\nincsrc "lyra_temple_zora.asm"',
        f'incsrc "{ROOT / "Sprites/NPCs/eon_zora_elder.asm"}"\n'
        f'incsrc "{ROOT / "Sprites/NPCs/zora.asm"}"\n'
        f'incsrc "{ROOT / "Sprites/NPCs/lyra_temple_zora.asm"}"',
    )
    sram = (ROOT / "Core/sram.asm").read_text()
    quest_symbols = sram[sram.index("EonJabuQuest "):sram.index("\n", sram.index("!JabuEntrance ="))]
    fixed_asm = fixed_asm.replace("org $2C8000", f"""!DISABLE_SPRITES = 0
!DISABLE_PATCHES = 0
{quest_symbols}
EonJabu_Sheet = $6BA800
EonJabu_Sheet5 = $6BB000
AbyssGbc_RemapBg = $2CF800
SprMiscC = $0DE0
SprMiscD = $0E90
Overworld_DrawMap16_Persist = $1BC97C
org $1BC97C
  STA.l $7E2000,X : RTL
SprXH = $0D30
SprYH = $0D20
Sprite_CheckDamageToPlayerSameLayer = $06F129
Sprite_SpawnSparkleGarnish = $058008
org $37FA10
incsrc "{ROOT / 'Sprites/NPCs/eon_jabu_quest.asm'}"
org $2C8000""")
    asm_path.write_text(fixed_asm, encoding="utf-8")

    proc = subprocess.run(
        [
            find_asar(),
            "--no-title-check",
            "--fix-checksum=off",
            f"-I{ROOT}",
            "--symbols=wla",
            f"--symbols-path={sym_path}",
            str(asm_path),
            str(rom_path),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(f"asar failed:\n{proc.stdout}\n{proc.stderr}")

    labels = {
        name: (int(bank, 16) << 16) | int(offset, 16)
        for bank, offset, name in re.findall(
            r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+([A-Za-z0-9_.:]+)$",
            sym_path.read_text(encoding="utf-8"),
            re.M,
        )
    }
    return rom_path.read_bytes(), labels


def _run_jsl(
    f: Fixture,
    addr: int,
    *,
    a: int = 0,
    x: int = 0,
    y: int = 0,
    db: int = 0x2C,
    m16: bool = False,
    x16: bool = False,
    max_steps: int = 20000,
) -> None:
    p = f.cpu
    p.k = (addr >> 16) & 0xFF
    p.pc = addr & 0xFFFF
    p.a = a & (0xFFFF if m16 else 0xFF)
    p.x = x & (0xFFFF if x16 else 0xFF)
    p.y = y & (0xFFFF if x16 else 0xFF)
    p.db = db
    p.dp = 0x0000
    p.e = False
    p.mf = not m16
    p.xf = not x16
    p.c = False
    sp0 = p.sp
    for b in (p.k, 0x6F, 0xFF):
        f.put(p.sp, b)
        p.sp -= 1
    for _ in range(max_steps):
        if p.pc == 0x7000 and p.k == ((addr >> 16) & 0xFF):
            assert p.sp == sp0, f"Stack imbalance: {p.sp:#x} != {sp0:#x}"
            assert not f.bad_writes, f"Bad writes: {f.bad_writes}"
            return
        f.lib.cpu_runOpcode(f.p)
    raise AssertionError(f"Instruction limit at ${p.k:02X}:{p.pc:04X}")


class ZoraDispatchAndPaletteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-zora-test-")
        tmp = Path(cls._tmp.name)
        cls.rom, cls.labels = _build_fixture(tmp)

        lakesnes = find_lakesnes()
        lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls.lib = lib

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _fresh(self) -> Fixture:
        f = Fixture(self.lib, self.rom, self.labels)
        self.addCleanup(f.close)
        f.put(0x7E1FFD, 0x00)  # Sprite_CheckActive -> C=1
        f.word(0x90, 0x0800)
        f.word(0x92, 0x0A20)
        return f

    def test_zora_long_routing_subtype_before_worldflag(self) -> None:
        cases = [
            # (label, room, indoors, worldflag, subtype, area, exp_misc_g)
            ("princess_105", 0x0105, 1, 1, 0, 0x1E, 1),
            ("keeper_9A_indoors", 0x009A, 1, 1, 0, 0x91, 0),
            ("eon_zora_dw", 0x0000, 0, 1, 0, 0x79, 2),
            ("eon_elder_dw_sub1", 0x0000, 0, 1, 1, 0x79, 3),
            ("eon_elder_lw_sub1", 0x0000, 0, 0, 1, 0x1E, 3),
            ("lyra_temple_zora_90", 0x0000, 0, 0, 0, 0x90, 0),
        ]
        for name, room, ind, wf, sub, area, exp_g in cases:
            with self.subTest(name):
                f = self._fresh()
                f.word(0xA0, room)
                f.put(0x1B, ind)
                f.put(0x0FFF, wf)
                f.put(0x0E30 + 2, sub)
                f.put(0x8A, area)
                f.put(0x0ED0 + 2, 0xAA)
                f.put(0x7EE000, 12)
                _run_jsl(f, self.labels["Sprite_Zora_Long"], x=2)
                self.assertEqual(f.get(0x0ED0 + 2), exp_g)

    def test_village_residents_remember_spawn_and_preserve_quest(self) -> None:
        # Original phase-one residents in each map keep their normal role.
        for area, x, y, first_line in ((0x70, 0x100, 0xCD0, 0x234),
                                       (0x73, 0x770, 0xCF0, 0x235),
                                       (0x70, 0x140, 0xD90, 0),
                                       (0x73, 0x7B0, 0xC90, 0)):
            with self.subTest(area=area, x=x, y=y):
                f = self._fresh()
                f.put(0x8A, area)
                f.put(0x0D32, x >> 8)
                f.put(0x0D12, x & 255)
                f.put(0x0D22, y >> 8)
                f.put(0x0D02, y & 255)
                _run_jsl(f, self.labels["EonJabu_PrepareVillageActor"], x=2)
                self.assertEqual(f.get(0x0DE2), area if first_line else 0)
                # Wander away from the spawn and accept each line. Hearing a
                # resident never grants the ring, Pearl or quest progress.
                f.put(0x0D12, 0x30)
                f.put(0x1FF9, 1)
                for state, line in ((0, first_line), (0xA2, first_line),
                                    (0xA3, 0x237), (0xA4, 0x238)):
                    f.put(0x7EF481, state)
                    _run_jsl(f, self.labels["EonJabu_ResidentTalk"], x=2)
                    message = f.get(0x1CF0) | f.get(0x1CF1) << 8
                    self.assertEqual(message, line if first_line else 0)
                    self.assertEqual(f.cpu.c, bool(first_line))
                    self.assertEqual(f.get(0x7EF481), state)

    def test_jabu_offering_sequence_through_sprite_dispatch(self) -> None:
        f = self._fresh()
        state = 0x7EF481
        f.put(0x0FFF, 1)
        f.put(0x10, 9)

        def frame(area, x, y, *, room=0, entry=0, subtype=0, accept=True):
            f.put(0x8A, area)
            f.put(0x1B, bool(room))
            f.word(0xA0, room)
            f.word(0x010E, entry)
            f.put(0x0D32, x >> 8)
            f.put(0x0D12, x & 255)
            f.put(0x0D22, y >> 8)
            f.put(0x0D02, y & 255)
            f.put(0x0E32, subtype)
            f.put(0x1FF9, accept)
            _run_jsl(f, self.labels["Sprite_Zora_Long"], x=2)
            return f.get(state)

        # Ordinary residents, unsolicited contact, visiting the Elder early
        # and entering the other half of the grotto cannot start the errand.
        self.assertEqual(frame(0x7D, 0xB40, 0xE80), 0)
        self.assertEqual(f.get(0x0ED2), 3)
        self.assertEqual(frame(0x7A, 0x530, 0xE90, accept=False), 0)
        self.assertEqual(frame(0x7A, 0x530, 0xE90), 0xA1)
        self.assertEqual(frame(0x7D, 0xB40, 0xE80, accept=False), 0xA1)
        self.assertEqual(frame(0x7D, 0xB40, 0xE80), 0xA2)
        self.assertEqual(frame(0x7A, 0x530, 0xE90), 0xA2)
        self.assertEqual(frame(0, 0, 0, room=0x11E, entry=0x55, subtype=6), 0xA2)
        self.assertEqual(frame(0, 0, 0, room=0x11E, entry=0x3D, subtype=6), 0xA3)
        # Dedicated 0x117 (Ent $41) Submerged Sacred Pearl Grotto works cleanly while rejecting Ent $55
        f.put(state, 0xA2)
        self.assertEqual(frame(0, 0, 0, room=0x117, entry=0x55, subtype=6), 0xA2)
        self.assertEqual(frame(0, 0, 0, room=0x117, entry=0x41, subtype=6), 0xA3)
        self.assertEqual(frame(0x7D, 0xB40, 0xE80), 0xA3)
        self.assertEqual(frame(0x7A, 0x530, 0xE90), 0xA4)
        for _ in range(24):
            frame(0x7A, 0x530, 0xE90)
        self.assertEqual(f.get(0x10), 9)
        f.put(0xF0, 8)
        f.put(0x1FF8, 1)
        frame(0x7A, 0x530, 0xE90)
        self.assertEqual((f.get(0x10), f.get(0x010E)), (0x0F, 0x9E))

    def test_eon_zora_elder_actions_and_withrod_oam_bounds(self) -> None:
        # Step Sprite_EonZoraElder_Main + Draw across actions 0 (Idle), 1 (Surprised), 2 (WithRod)
        for action, start_frame, expected_frames in (
            (0, 0, {0, 1}),
            (1, 2, {2}),
            (2, 3, {3}),
        ):
            with self.subTest(action=action):
                f = self._fresh()
                # Also call via Sprite_Zora_Long with WORLDFLAG=1, SprSubtype=1!
                f.put(0x0FFF, 1)
                f.put(0x0E30 + 1, 1)
                f.put(0x0D80 + 1, action)
                f.put(0x0D90 + 1, start_frame)
                f.put(0x0E00 + 1, 0)
                seen_frames = set()
                for _ in range(45):
                    _run_jsl(f, self.labels["Sprite_Zora_Long"], x=1)
                    fr = f.get(0x0D90 + 1)
                    self.assertLessEqual(fr, 3, f"Action {action} produced OOB frame {fr}")
                    seen_frames.add(fr)
                self.assertTrue(seen_frames.issubset(expected_frames), f"{seen_frames} vs {expected_frames}")
                if action == 2:
                    # Frame 3 draws 3 tiles descending X=2..0: chr $6C, $6A, $69 at OAM[0..2]
                    chrs = [f.get(0x0800 + i * 4 + 2) for i in range(3)]
                    self.assertEqual(chrs, [0x6C, 0x6A, 0x69])

    def test_lyra_temple_zora_day_night_and_hour_refresh(self) -> None:
        f = self._fresh()
        f.put(0x1B, 0)       # outdoors
        f.put(0x8A, 0x90)    # SW $90
        f.put(0x0FFF, 0)     # WORLDFLAG=0
        f.put(0x0E30 + 3, 0) # SprSubtype=0
        f.put(0x0DA0 + 3, 0) # SprMiscA=0
        f.put(0x15, 0)
        f.put(0x7EE000, 12)  # Midday (12:00)

        # Frame 1: Hour 12 loads SP3[1..7] & SP4[1..7] via LoadDayNightPaletteEffect with DB=$00
        _run_jsl(f, self.labels["Sprite_Zora_Long"], x=3)
        self.assertEqual(f.get(0x7E1FFE), 0x00, "LoadDayNightPaletteEffect must see DB=$00")
        self.assertEqual(f.get(0x15), 1)
        self.assertEqual(f.get(0x0DA0 + 3), 12 | 0x80)
        head_day = [f.get(0x7EC662 + i * 2) | (f.get(0x7EC663 + i * 2) << 8) for i in range(7)]
        body_day = [f.get(0x7EC682 + i * 2) | (f.get(0x7EC683 + i * 2) << 8) for i in range(7)]
        self.assertEqual(head_day, PROTECTOR_HEAD)
        self.assertEqual(body_day, PROTECTOR_BODY)

        # Frame 2: Same hour (12) -> skips palette reload ($15 stays 1)
        _run_jsl(f, self.labels["Sprite_Zora_Long"], x=3)
        self.assertEqual(f.get(0x15), 1)

        # Frame 3: Hour changes to 20 (Night) -> re-syncs with night tinting & bumps $15
        f.put(0x7EE000, 20)
        _run_jsl(f, self.labels["Sprite_Zora_Long"], x=3)
        self.assertEqual(f.get(0x15), 2)
        self.assertEqual(f.get(0x0DA0 + 3), 20 | 0x80)
        head_night = [f.get(0x7EC662 + i * 2) | (f.get(0x7EC663 + i * 2) << 8) for i in range(7)]
        body_night = [f.get(0x7EC682 + i * 2) | (f.get(0x7EC683 + i * 2) << 8) for i in range(7)]
        self.assertEqual(head_night, [_night_tint(c) for c in PROTECTOR_HEAD])
        self.assertEqual(body_night, [_night_tint(c) for c in PROTECTOR_BODY])

        # Frame 4: Hour 0 (Midnight, $00 | $80 = $80) still triggers & caches non-zero!
        f.put(0x7EE000, 0)
        _run_jsl(f, self.labels["Sprite_Zora_Long"], x=3)
        self.assertEqual(f.get(0x15), 3)
        self.assertEqual(f.get(0x0DA0 + 3), 0x80)


if __name__ == "__main__":
    unittest.main(verbosity=2)
