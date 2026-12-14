#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for Option 1 Goron-D6 Integrations:
  1. $AF Track Lever toggle + SpeedSwitch ($36) + Bombchu target exclusion ($D7/$D9/$97).
  2. Mounted Minecart ($35) Curl/Roll suppression + Minecart_TryMidRideFeatherJump $0B Y suppress.
  3. Room $78 Lanmolas ($54) Spiked-Roll stagger (Action $07, TimerC $30, TimerE $60, HP>2 -> -2)
     and unspiked punch/roll surfacing guard during Action $06.
  4. $C8 King Dodongo ($92) masked-skull (SprMiscB < 3) Spiked-Roll clash (HP -= 2 clamped >= $08,
     SprRecoil=$18, SFX, RollState=$04, $031F=$10) vs harmless tink vs unmasked damage.
  5. D6HotFloor_OnRoomLoad walkable ($00-only) $DE stamping in $99/$B9/$DA/$C8, track & door-apron
     preservation, DW/Outdoors/non-D6 exclusion, and M=8/16 ABI transparency.
  6. GoronCast ($0B) reactions & fast-bob animation across D6 Foreman, B2 Crew, Outside Mines,
     Village Elder, and Punching Trainer.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Fixture  # noqa: E402
import test_equip_masks_and_rings as emr  # noqa: E402
import test_goron_villager_cast as gvc  # noqa: E402


def _build_goron_d6_rom() -> tuple[bytes, dict[str, int]]:
    asar = shutil.which("asar")
    assert asar, "asar binary required"
    with tempfile.TemporaryDirectory(prefix="oos-goron-d6-") as tmp:
        td = Path(tmp)
        # First build standard equip_masks_and_rings ROM (contains real Bank $7B Goron Mask + Bank $6C ExtraMasks)
        base_rom, base_labels = emr._assemble(td)
        mc_src = (ROOT / "Sprites/Objects/minecart.asm").read_text(encoding="utf-8", errors="replace")
        mc_block = emr._extract_brace_block(ROOT / "Sprites/Objects/minecart.asm", "Minecart_TryMidRideFeatherJump")
        assert "!Minecart_CurrentMask" in mc_src
        # Locate Bank $7B free tail past Goron_Bank7BEnd
        bank7b_end = base_labels["Goron_Bank7BEnd"]
        assert bank7b_end < 0x7BFF00, f"Unexpected Goron_Bank7BEnd {bank7b_end:#06X}"
        hit_near_addr = base_labels["Goron_HitAtPoint_Near"]

        patch_rom = td / "d6_patched.sfc"
        patch_rom.write_bytes(base_rom)
        patch_asm = td / "d6_patch.asm"
        patch_asm.write_text(
            f"""lorom
!Minecart_CurrentMask = $02B2
SFX2 = $012E

org $7BFF00
Goron_HitAtPoint_TestLong:
{{
  JSR ${hit_near_addr & 0xFFFF:04X}
  RTL
}}

org $319000
Minecart_JumpFired: db $00
Minecart_BeginRideJump:
  LDA.b #$01 : STA.l Minecart_JumpFired
  RTS

Minecart_TryMidRideFeatherJump_Test:
{{
  PHB : PHK : PLB
  LDA.b #$00 : STA.l Minecart_JumpFired
  JSR Minecart_TryMidRideFeatherJump
  PLB
  RTL
}}
Minecart_TryMidRideFeatherJump:
{{
{mc_block}
}}
""",
            encoding="utf-8",
        )
        # Note: Inside Minecart_TryMidRideFeatherJump, `LDA.w $0202`, `LDA.w !Minecart_CurrentMask` expect DBR=$00/$7E!
        # Replace `PHB : PHK : PLB` with keeping caller DBR=$7E so $02B2/$0202 read WRAM!
        patch_asm.write_text(
            f"""lorom
!Minecart_CurrentMask = $02B2
!LinkInCart           = $35
!MinecartCurrent      = $07EA
!MinecartCoastFlag    = $02
SFX2                  = $012E
RocsFeather             = $7EF34D
ItemBindingSavedVersion = $7EF3B9
ItemBindingSavedX       = $7EF3BB
LinkSomaria           = $02F5
DragYL                = $0B7C
DragYH                = $0B7D
DragXL                = $0B7E
DragXH                = $0B7F
SprMiscB              = $0DB0
SprMiscG              = $0ED0
SprTimerA             = $0DF0
SprDefl               = $0CAA
SprFloor              = $0F20

org $7BFF00
Goron_HitAtPoint_TestLong:
{{
  JSR ${hit_near_addr & 0xFFFF:04X}
  RTL
}}

org $319000
LinkItem_JumpFeather:
  LDA.b #$01 : STA.l $7ECF90
  RTL

Minecart_TryMidRideFeatherJump_Test:
{{
  LDA.b #$00 : STA.l $7ECF90
  JSL Minecart_TryMidRideFeatherJump
  RTL
}}
Minecart_TryMidRideFeatherJump:
{{
{mc_block}
}}
""",
            encoding="utf-8",
        )
        sym2 = td / "d6_patch.sym"
        res = subprocess.run(
            [asar, "--no-title-check", f"--symbols=wla", f"--symbols-path={sym2}", str(patch_asm), str(patch_rom)],
            capture_output=True, text=True, check=False,
        )
        assert res.returncode == 0, f"asar patch failed:\n{res.stdout}\n{res.stderr}"
        labels = dict(base_labels)
        labels.update(emr._parse_sym(sym2) if hasattr(emr, "_parse_sym") else gvc.parse_sym(sym2))
        return patch_rom.read_bytes(), labels


def _make_cpu(rom: bytes, labels: dict[str, int]) -> Fixture:
    lib = load_lakesnes_lib(find_lakesnes())
    assert lib is not None, "lakesnes shared lib required"
    f = Fixture(lib, rom, labels)
    # Seed RAM mirror read/write sanity defaults cleanly
    return f


def _word16(f: Fixture, addr: int) -> int:
    return f.get(addr) | (f.get(addr + 1) << 8)


def _call_jsl(f: Fixture, name: str, *, a: int = 0, x: int = 0, y: int = 0,
              dbr: int = 0x7E, m8: bool = True, x8: bool = True,
              limit: int = 50000) -> tuple[int, int, int, int, bool, bool]:
    cpu = f.cpu
    addr = f.labels[name]
    cpu.k = (addr >> 16) & 0xFF
    cpu.pc = addr & 0xFFFF
    cpu.db = dbr & 0xFF
    cpu.dp = 0x0000
    cpu.mf = m8
    cpu.xf = x8
    cpu.a = a & (0xFF if m8 else 0xFFFF)
    cpu.x = x & (0xFF if x8 else 0xFFFF)
    cpu.y = y & (0xFF if x8 else 0xFFFF)
    sp = cpu.sp
    # RTL returns to (pushed + 1), so pushing $30:$7000 returns cleanly to $30:$7001
    f.put(sp, 0x30)
    f.put(sp - 1, 0x70)
    f.put(sp - 2, 0x00)
    cpu.sp -= 3
    for _ in range(limit):
        cur = (cpu.k << 16) | cpu.pc
        if cur == 0x307001:
            assert cpu.sp == sp, f"{name} stack imbalance: {cpu.sp:#x} != {sp:#x}"
            return cpu.a, cpu.x, cpu.y, cpu.db, cpu.mf, cpu.xf
        if cur in f.stubs:
            f.stub(f.stubs[cur])
        f.lib.cpu_runOpcode(f.p)
    raise AssertionError(f"{name} exceeded {limit} opcodes at {cpu.k:02X}:{cpu.pc:04X}")


def _seed_goron_owned(f: Fixture):
    f.put(0x7EF466, 1)       # GoronMaskOwned
    f.put(0x7E02B2, 0x0B)    # CurrentMask = Goron
    f.put(0x7E0010, 0x07)    # Module 07 (underworld gameplay)
    f.put(0x7E001B, 0x01)    # Indoors
    f.put(0x7E00EE, 0x00)    # Floor layer 0


def _seed_sprite(f: Fixture, slot: int, stype: int, x: int, y: int, *,
                 action: int = 0, subtype: int = 0, floor: int = 0,
                 health: int = 16, misc_b: int = 0, timer_a: int = 0,
                 timer_c: int = 0, timer_e: int = 0, recoil: int = 0,
                 gfx_props: int = 0, nbr_oam: int = 1):
    f.put(0x0DD0 + slot, 0x09)
    f.put(0x0E20 + slot, stype)
    f.put(0x0E30 + slot, subtype)
    f.put(0x0F20 + slot, floor)
    f.put(0x0D10 + slot, x & 0xFF)
    f.put(0x0D30 + slot, (x >> 8) & 0xFF)
    f.put(0x0D00 + slot, y & 0xFF)
    f.put(0x0D20 + slot, (y >> 8) & 0xFF)
    f.put(0x0D80 + slot, action)
    f.put(0x0D90 + slot, action)
    f.put(0x0E50 + slot, health)
    f.put(0x0DB0 + slot, misc_b)
    f.put(0x0DF0 + slot, timer_a)
    f.put(0x0E10 + slot, timer_c)
    f.put(0x0F10 + slot, timer_e)
    f.put(0x0EA0 + slot, recoil)
    f.put(0x0E60 + slot, gfx_props)
    f.put(0x0E40 + slot, nbr_oam)


class TestGoronD6Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rom, cls.labels = _build_goron_d6_rom()
        cls.cast_rom, cls.cast_labels, _ = gvc.build_rom()
        cls.cast_lib = gvc.lakesnes_lib()

    def test_01_mineswitch_toggle_speed_and_bombchu_exclusions(self):
        f = _make_cpu(self.rom, self.labels)
        _seed_goron_owned(f)
        # Room $00D8 (normal D6 track room): two $AF levers + one SpeedSwitch ($AF action 2/3)
        f.word(0x7E00A0, 0x00D8)
        f.word(0x00, 0x0180)
        f.word(0x02, 0x0140)
        f.put(0x06, 0x06)

        # Normal lever slot 0: subtype 1, Action 0 -> 1
        _seed_sprite(f, 0, 0xAF, 0x0180, 0x0140, action=0, subtype=1, gfx_props=0x40, nbr_oam=0x82)
        f.put(0x7E0241, 0x00)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=4, dbr=0x7E)
        self.assertEqual(f.get(0x0D80), 0x01)
        self.assertEqual(f.get(0x0D90), 0x01)
        self.assertEqual(f.get(0x7E0241), 0x01)
        self.assertEqual(f.get(0x0DF0), 0x10)
        self.assertEqual(f.get(0x7E012F), 0x25)

        # Debounce guard: TimerA != 0 refuses second flip
        f.put(0x7E012F, 0x00)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=4, dbr=0x7E)
        self.assertEqual(f.get(0x0D80), 0x01)
        self.assertEqual(f.get(0x7E012F), 0x00)

        # Clear TimerA -> toggles back 1 -> 0
        f.put(0x0DF0, 0x00)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=4, dbr=0x7E)
        self.assertEqual(f.get(0x0D80), 0x00)
        self.assertEqual(f.get(0x0D90), 0x00)
        self.assertEqual(f.get(0x7E0241), 0x00)
        self.assertEqual(f.get(0x7E012F), 0x25)

        # Express lever (actions 2/3): D6CrewSystems decides; this mask-only
        # fixture stubs it to refuse, so 2 stays 2 with the cooldown set.
        # 3 -> 2 always turns it off. $36 is never written (shared scratch).
        # The real engage path is Tests/test_d6_express_payoff.py.
        f.put(0x0DF0, 0x00)
        f.put(0x0D80, 0x02)
        f.put(0x7E0036, 0x5A)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=4, dbr=0x7E)
        self.assertEqual(f.get(0x0D80), 0x02)
        self.assertEqual(f.get(0x0DF0), 0x10)
        f.put(0x0DF0, 0x00)
        f.put(0x0D80, 0x03)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=4, dbr=0x7E)
        self.assertEqual(f.get(0x0D80), 0x02)
        self.assertEqual(f.get(0x7E0036), 0x5A)

        # Bombchu targets in $00D7 and $00D9 must NOT toggle
        for chu_room in (0x00D7, 0x00D9):
            f.word(0x7E00A0, chu_room)
            _seed_sprite(f, 0, 0xAF, 0x0180, 0x0140, action=0, subtype=0)
            f.put(0x7E0240, 0x00)
            f.put(0x7E012F, 0x00)
            _call_jsl(f, "Goron_HitAtPoint_TestLong", a=4, dbr=0x7E)
            self.assertEqual(f.get(0x0D80), 0x00, f"Room {chu_room:#04X} Bombchu AF flipped!")
            self.assertEqual(f.get(0x7E0240), 0x00)
            self.assertEqual(f.get(0x7E012F), 0x00)

        # Room $0097: stationary north-shutter Bombchu target at ($0E90, $1340) sub=0 floor=0 refuses
        f.word(0x7E00A0, 0x0097)
        f.word(0x00, 0x0E90)
        f.word(0x02, 0x1340)
        _seed_sprite(f, 0, 0xAF, 0x0E90, 0x1340, action=0, subtype=0, floor=0)
        f.put(0x7E012F, 0x00)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=4, dbr=0x7E)
        self.assertEqual(f.get(0x0D80), 0x00)
        self.assertEqual(f.get(0x7E012F), 0x00)

        # Non-target $AF in Room $0097 at a different tile still flips
        _seed_sprite(f, 0, 0xAF, 0x0E10, 0x1340, action=0, subtype=0, floor=0)
        f.word(0x00, 0x0E10)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=4, dbr=0x7E)
        self.assertEqual(f.get(0x0D80), 0x01)

    def test_02_minecart_curl_and_feather_y_suppression(self):
        f = _make_cpu(self.rom, self.labels)
        _seed_goron_owned(f)

        # While in minecart ($35 != 0), Y press does NOT start Curl and leaves $F4 bit $40 intact
        f.put(0x7E0035, 0x01)
        f.put(0x7E00F4, 0x40)
        f.put(0x7E00F0, 0x40)
        f.put(self.labels["Goron_RollState"], 0x00)
        _call_jsl(f, "Goron_YActionTick", dbr=0x7E)
        self.assertEqual(f.get(self.labels["Goron_RollState"]), 0x00)
        self.assertEqual(f.get(0x7E00F4) & 0x40, 0x40)

        # If already in Spiked Roll ($03) and boarding cart ($35 != 0), Goron_YActionTick cancels roll cleanly
        f.put(self.labels["Goron_RollState"], 0x03)
        f.put(self.labels["Goron_RollTimer"], 20)
        f.put(0x7E02E4, 0x01)
        f.put(0x7E011C, 0x02)
        _call_jsl(f, "Goron_YActionTick", dbr=0x7E)
        self.assertEqual(f.get(self.labels["Goron_RollState"]), 0x00)
        self.assertEqual(f.get(0x7E02E4), 0x00)
        self.assertEqual(f.get(0x7E011C), 0x00)

        # Extracted Minecart_TryMidRideFeatherJump: suppresses Y-bound Feather ($0202=$11) for $0B,
        # allows X-bound Feather ($7EF3BB=$11) for $0B and Y-bound Feather for Human ($00)
        f.put(0x7EF34D, 0x01)  # RocsFeather owned
        f.put(0x7EF3B9, 0x01)  # ItemBindingSavedVersion = 1
        f.put(0x7E07EA, 0x01)  # !MinecartCurrent = 1 (in cart slot 1)
        f.put(0x7E0035, 0x01)
        f.put(0x7E0202, 0x11)  # Y = Feather
        f.put(0x7EF3BB, 0x00)  # X = none
        f.put(0x7E00F4, 0x40)
        f.put(0x7E00F6, 0x00)
        f.put(0x7E02B2, 0x0B)
        _call_jsl(f, "Minecart_TryMidRideFeatherJump_Test", x=1, dbr=0x7E)
        self.assertEqual(f.get(0x7ECF90), 0x00)

        f.put(0x7E0035, 0x01)
        f.put(0x7E02B2, 0x00)
        f.put(0x7E00F4, 0x40)
        _call_jsl(f, "Minecart_TryMidRideFeatherJump_Test", x=1, dbr=0x7E)
        self.assertEqual(f.get(0x7ECF90), 0x01)

        f.put(0x7E0035, 0x01)
        f.put(0x7E02B2, 0x0B)
        f.put(0x7E0202, 0x00)
        f.put(0x7EF3BB, 0x11)  # X = Feather
        f.put(0x7E00F4, 0x00)
        f.put(0x7E00F6, 0x40)
        f.put(0x7E07EA, 0x01)
        _call_jsl(f, "Minecart_TryMidRideFeatherJump_Test", x=1, dbr=0x7E)
        self.assertEqual(f.get(0x7ECF90), 0x01)

    def test_03_room78_lanmolas_spiked_roll_stagger_and_unspiked_block(self):
        f = _make_cpu(self.rom, self.labels)
        _seed_goron_owned(f)
        f.word(0x7E00A0, 0x0078)
        _seed_sprite(f, 0, 0x54, 0x0180, 0x0180, action=0x06, health=10)

        # Unspiked punch/roll at 18px offset is blocked during Action $06 surfacing
        f.word(0x00, 0x0192)  # (SprX+8=0x188) + 10 -> 10 < 24
        f.word(0x02, 0x0188)
        f.put(0x06, 0x06)
        f.put(self.labels["Goron_RollState"], 0x02)  # unspiked roll
        f.put(0x7E012E, 0x00)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=4, dbr=0x7E)
        self.assertEqual(f.get(0x0D80), 0x06)
        self.assertEqual(f.get(0x0E50), 10)
        self.assertEqual(f.get(0x7E012E), 0x05)

        # Spiked Roll ($03) staggers into Action $07, TimerC=$30, TimerE=$60, HP > 2 -> -2
        f.put(self.labels["Goron_RollState"], 0x03)
        f.word(0x00, 0x019E)  # 22px from center (SprX+8=0x188) -> wide boss hitbox catches it
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=8, dbr=0x7E)
        self.assertEqual(f.get(0x0D80), 0x07)
        self.assertEqual(f.get(0x0E10), 0x30)  # SprTimerC
        self.assertEqual(f.get(0x0F10), 0x60)  # SprTimerE
        self.assertEqual(f.get(0x0EA0), 0x10)  # SprRecoil
        self.assertEqual(f.get(0x0E50), 8)

        # Non-lethal stagger: HP == 2 stays at 2 cleanly
        _seed_sprite(f, 0, 0x54, 0x0180, 0x0180, action=0x06, health=2)
        f.word(0x00, 0x0188)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=8, dbr=0x7E)
        self.assertEqual(f.get(0x0D80), 0x07)
        self.assertEqual(f.get(0x0E50), 2)

        # Once staggered (Action $07), Punch deals normal damage
        f.put(0x0EA0, 0x00)
        f.put(self.labels["Goron_RollState"], 0x00)
        f.put(0x0E50, 10)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=4, dbr=0x7E)
        self.assertEqual(f.get(0x0E50), 6)

    def test_04_roomc8_king_dodongo_masked_spiked_clash_and_tink(self):
        f = _make_cpu(self.rom, self.labels)
        _seed_goron_owned(f)
        f.word(0x7E00A0, 0x00C8)
        f.word(0x7E0022, 0x0170)
        f.word(0x7E0020, 0x0198)
        _seed_sprite(f, 0, 0x92, 0x0180, 0x0190, health=0x28, misc_b=0x00)
        f.word(0x00, 0x019A)  # 18px right of center -> catches Dodongo's large mask/jaw
        f.word(0x02, 0x0198)
        f.put(0x06, 0x06)

        # Punch & unspiked Roll against masked King Dodongo: 0 dmg tink
        for state in (0x00, 0x02):
            f.put(self.labels["Goron_RollState"], state)
            f.put(0x7E012E, 0x00)
            _call_jsl(f, "Goron_HitAtPoint_TestLong", a=4, dbr=0x7E)
            self.assertEqual(f.get(0x0E50), 0x28)
            self.assertEqual(f.get(0x0EA0), 0x00)
            self.assertEqual(f.get(0x7E012E), 0x05)

        # Spiked Roll ($03) clashes, chips HP -= 2 ($28 -> $26), sets Recoil=$18, SFX,
        # transitions Goron into armored bonk (RollState=$04, RollTimer=10, $031F=$10)
        f.put(self.labels["Goron_RollState"], 0x03)
        f.put(0x7E031F, 0x00)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=8, dbr=0x7E)
        self.assertEqual(f.get(0x0E50), 0x26)
        self.assertEqual(f.get(0x0EA0), 0x18)
        self.assertEqual(f.get(0x7E012F), 0x21)
        self.assertEqual(f.get(0x7E012E), 0x05)
        self.assertEqual(f.get(self.labels["Goron_RollState"]), 0x04)
        self.assertEqual(f.get(self.labels["Goron_RollTimer"]), 10)
        self.assertEqual(f.get(0x7E031F), 0x10)
        self.assertEqual(f.get(0x7E011C), 0x02)

        # Clamp check: HP=$09 -> $08 and HP=$08 stays >= $08 while SprMiscB < 3
        for hp_in, hp_out in ((0x0A, 0x08), (0x09, 0x08), (0x08, 0x08)):
            f.put(self.labels["Goron_RollState"], 0x03)
            f.put(0x0E50, hp_in)
            f.put(0x0EA0, 0x00)
            f.put(0x0DB0, 0x02)
            _call_jsl(f, "Goron_HitAtPoint_TestLong", a=8, dbr=0x7E)
            self.assertEqual(f.get(0x0E50), hp_out)

        # Unmasked (SprMiscB >= 3): takes normal Goron damage (6 dmg punch)
        f.put(self.labels["Goron_RollState"], 0x00)
        f.put(0x0DB0, 0x03)
        f.put(0x0EA0, 0x00)
        f.put(0x0E50, 0x10)
        _call_jsl(f, "Goron_HitAtPoint_TestLong", a=6, dbr=0x7E)
        self.assertEqual(f.get(0x0E50), 0x0A)

    def test_05_d6_hot_floor_room_load_and_abi_safety(self):
        f = _make_cpu(self.rom, self.labels)
        colmap = 0x7F2000

        def reset_colmap(room_id: int, *, indoors: int = 1, world: int = 0):
            for i in range(4096):
                f.put(colmap + i, 0x00)
            f.put(0x7E001B, indoors)
            f.put(0x7E0FFF, world)
            f.word(0x7E00A0, room_id)

        # Room $0099 SE dock (42..53, 46..53): skips pre-seeded track $B0 & statue $01
        reset_colmap(0x0099)
        f.put(colmap + (48 * 64 + 45), 0xB0)
        f.put(colmap + (48 * 64 + 52), 0x01)
        f.word(0x00, 0x1234)
        f.word(0x02, 0x5678)
        f.word(0x04, 0x9ABC)
        res = _call_jsl(f, "D6HotFloor_OnRoomLoad", a=0xBEEF, x=0x1122, y=0x3344,
                        dbr=0x7F, m8=False, x8=False)
        self.assertEqual(res, (0xBEEF, 0x1122, 0x3344, 0x7F, False, False))
        self.assertEqual(_word16(f, 0x00), 0x1234)
        self.assertEqual(_word16(f, 0x02), 0x5678)
        self.assertEqual(_word16(f, 0x04), 0x9ABC)
        self.assertEqual(f.get(colmap + (46 * 64 + 42)), 0xDE)
        self.assertEqual(f.get(colmap + (53 * 64 + 53)), 0xDE)
        self.assertEqual(f.get(colmap + (48 * 64 + 45)), 0xB0)
        self.assertEqual(f.get(colmap + (48 * 64 + 52)), 0x01)
        self.assertEqual(f.get(colmap + (45 * 64 + 42)), 0x00)

        # Wave 10 quarry small-key chest and its approach stay cool.
        reset_colmap(0x00B9)
        f.put(colmap + (10 * 64 + 49), 0x01)  # chest solid
        res8 = _call_jsl(f, "D6HotFloor_OnRoomLoad", a=0x5A, x=0x12, y=0x34,
                         dbr=0x01, m8=True, x8=True)
        self.assertEqual(res8, (0x5A, 0x12, 0x34, 0x01, True, True))
        for y in range(9, 14):
            for x in range(48, 52):
                if (x, y) != (49, 10):
                    self.assertEqual(f.get(colmap + (y * 64 + x)), 0x00)
        self.assertEqual(f.get(colmap + (10 * 64 + 49)), 0x01)
        self.assertEqual(f.get(colmap + (14 * 64 + 48)), 0x00)

        # Room $00DA SW hollow ring leaves interior island (12..19, 47..50) cool $00
        reset_colmap(0x00DA)
        _call_jsl(f, "D6HotFloor_OnRoomLoad", dbr=0x01)
        self.assertEqual(f.get(colmap + (45 * 64 + 10)), 0xDE)
        self.assertEqual(f.get(colmap + (52 * 64 + 21)), 0xDE)
        self.assertEqual(f.get(colmap + (48 * 64 + 15)), 0x00)

        # Room $00C8 boss arena heats wings & north rim while leaving south door apron (44..49) cool
        reset_colmap(0x00C8)
        _call_jsl(f, "D6HotFloor_OnRoomLoad", dbr=0x7F, m8=False, x8=False)
        self.assertEqual(f.get(colmap + (39 * 64 + 44)), 0xDE)
        self.assertEqual(f.get(colmap + (56 * 64 + 40)), 0xDE)
        self.assertEqual(f.get(colmap + (56 * 64 + 52)), 0xDE)
        for apron_x in range(44, 50):
            self.assertEqual(f.get(colmap + (56 * 64 + apron_x)), 0x00)
            self.assertEqual(f.get(colmap + (57 * 64 + apron_x)), 0x00)

        # Exclusions: DW $40, outdoors ($1B=0), other room ($0098), $A1 != 0 -> zero $DE writes
        for rid, ind, wld in ((0x0099, 1, 0x40), (0x0099, 0, 0), (0x0098, 1, 0), (0x0199, 1, 0)):
            reset_colmap(rid, indoors=ind, world=wld)
            _call_jsl(f, "D6HotFloor_OnRoomLoad", dbr=0x01)
            self.assertEqual(sum(1 for i in range(4096) if f.get(colmap + i) == 0xDE), 0)

    def test_06_goron_cast_goron_mask_reactions_and_fast_bob(self):
        if self.cast_lib is None:
            self.skipTest("lakesnes unavailable")
        h = gvc.Harness(self.cast_lib, self.cast_rom, self.cast_labels)

        def setup_common(room: int, *, mask: int, crystals: int = 0, hammer: int = 0, gloves: int = 0, frame: int = 0x10):
            h.ram[:] = bytearray(0x20000)
            h.msg_log.clear()
            h.talk_accept = True
            h.put(0x10, 0x09)
            h.put(0x1B, 0x01)
            h.put(0xA0, room & 0xFF)
            h.put(0xA1, room >> 8)
            h.put(0x1A, frame)
            h.put(0x02B2, mask)
            h.put(gvc.SRAM_CRYSTALS, crystals)
            h.put(gvc.SRAM_HAMMER, hammer)
            h.put(gvc.SRAM_GLOVES, gloves)
            h.put16(gvc.CAM_X, 0x0100)
            h.put16(gvc.CAM_Y, 0x0100)
            h.set_spr_pos(0x0150, 0x0160, slot=0)
            h.put16(gvc.LINK_X, 0x0150)
            h.put16(gvc.LINK_Y, 0x0170)

        # 1) D6 Entry Hall ($0098) Shift Foreman: $0B shows $01E2 + fast bob ($1A=$10 -> MiscC=1)
        setup_common(0x0098, mask=0x0B, frame=0x10)
        h.run_jsl(self.cast_labels["GoronCast_D6CrewMainHook"], x=0, dbr=0x2C)
        self.assertEqual(h.get(gvc.SPR_MISCC), 1)
        self.assertEqual(h.msg_log[-1], 0x01E2)

        # Cleared D6 crystal (!Crystal_D6_GoronMines=$01) overrides mask reaction ($01E4 + calm bob)
        setup_common(0x0098, mask=0x0B, crystals=0x01, frame=0x10)
        h.run_jsl(self.cast_labels["GoronCast_D6CrewMainHook"], x=0, dbr=0x2C)
        self.assertEqual(h.get(gvc.SPR_MISCC), 0)
        self.assertEqual(h.msg_log[-1], 0x01E4)

        # 2) Trapped B2 Blast Veteran ($00D7): the approved rescue line $02C3 in
        #    every form, and it frees him (D6CrewFlags $7EF448 bit3).
        setup_common(0x00D7, mask=0x0B)
        h.put(0x7EF448, 0x00)
        h.run_jsl(self.cast_labels["GoronCast_D6CrewMainHook"], x=0, dbr=0x2C)
        self.assertEqual(h.msg_log[-1], 0x02C3)
        self.assertEqual(h.get(0x7EF448), 0x08)

        # The outdoor foreman reacts to Goron Mask ($0B -> !GoronMsg_OutsideMinesGoronMask = $01B2).
        setup_common(0x00D8, mask=0x0B)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x36)
        h.run_jsl(self.cast_labels["GoronCast_OutsideMinesTalk"], x=0, dbr=0x2C)
        self.assertEqual(h.msg_log[-1], 0x01B2)

        # 4) Village Elder role in GoronCast_LongHook: $0B shows $01E2
        setup_common(0x00D8, mask=0x0B)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x36)
        h.put(gvc.GC_VRAM_STATE, 0x01)
        h.put(gvc.GC_LAST_AREA, 0x36)
        h.put(gvc.SPR_STATE, 0x09)
        h.put(gvc.SPR_SUBTYPE, gvc.SUB_ELDER)
        h.put(gvc.SPR_MISCB, gvc.ROLE_VILLAGE_ELDER)
        h.run_jsl(self.cast_labels["GoronCast_LongHook"], x=0, dbr=0x2C)
        self.assertEqual(h.msg_log[-1], 0x01E2)

        # 5) Punching Trainer role ($02): $0B shows $01E1 even without Power Gloves
        setup_common(0x00D8, mask=0x0B, gloves=0)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x36)
        h.put(gvc.SPR_MISCB, gvc.ROLE_PUNCH_TRAINER)
        h.run_jsl(self.cast_labels["GoronCast_PunchTalkHook"], x=0, dbr=0x2C)
        self.assertEqual(h.msg_log[-1], 0x01E1)


if __name__ == "__main__":
    unittest.main()
