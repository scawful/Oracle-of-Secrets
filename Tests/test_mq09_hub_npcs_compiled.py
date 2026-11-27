#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for MQ-09 hub NPC wiring.

Covers:
  1. Sprites/NPCs/maku_tree.asm + Core/progression.asm:
     - MakuTree_HasMetLink latches !Story_PendantQuest ($04) in OOSPROG on
       7 crystals ($01CA), reading $1CF0/$1CF1 directly even when DP $04-$09
       are clobbered by Sprite_SetupHitBox (!Hitbox = $0D).
     - Below 7 crystals and unsolicited visits do not latch !Story_PendantQuest.
  2. Sprites/NPCs/eon_zora_elder.asm (both EON_JABU_QUEST and no-Jabu builds):
     - Underwater village placement (OW $7D at $0B40,$0E80) syncs SprAction
       from EonJabuQuest and runs EonJabu_ElderTalk in Jabu builds, or shows
       shrine hints ($01AB/$01AC/$01BD, plus $01AF when all 3 pendants are
       owned) in no-Jabu builds.
     - Non-village placements (other maps, wrong coords, indoors) preserve
       existing SprAction, X animation states without clobbering or talking.
  3. Items/magic_rings.asm:
     - MagicRing_GrantUnfound grants 1 unfound ring bit into FOUNDRINGS,
       refuses when an unappraised ring is waiting or all 6 rings are owned,
       and selects the exact remaining candidate bit cleanly.
"""
from __future__ import annotations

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


def find_asar() -> str:
    found = shutil.which("asar")
    if found:
        return found
    fallback = Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")
    if fallback.is_file():
        return str(fallback)
    raise RuntimeError("Could not locate asar binary")


def _extract_brace_block(path: Path, label: str) -> str:
    txt = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(
        rf"^[ \t]*{re.escape(label)}:\s*\n[ \t]*\{{(.*?)^[ \t]*\}}",
        txt,
        re.M | re.S,
    )
    assert m, f"{label} not found in {path}"
    return m.group(1)


def _parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+([A-Za-z0-9_.:]+)$", line.strip())
        if m:
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def _build_fixture(*, enable_jabu: bool) -> tuple[bytes, dict[str, int]]:
    grant_unfound_body = _extract_brace_block(ROOT / "Items/magic_rings.asm", "MagicRing_GrantUnfound")
    sram_text = (ROOT / "Core/sram.asm").read_text(encoding="utf-8", errors="replace")
    if not enable_jabu:
        # Remove the automatic !EON_JABU_QUEST = 1 assignment for the no-Jabu build.
        sram_text = sram_text.replace("!EON_JABU_QUEST = 1", "; disabled for no-Jabu test")

    with tempfile.TemporaryDirectory(prefix="oos-mq09-test-") as td:
        tmp = Path(td)
        sram_override = tmp / "sram_test.asm"
        sram_override.write_text(sram_text, encoding="utf-8")

        asm_path = tmp / "fixture.asm"
        rom_path = tmp / "fixture.sfc"
        sym_path = tmp / "fixture.sym"
        rom_path.write_bytes(bytearray(0x200000))

        jabu_inc = (
            'org $37FA10\nincsrc "Sprites/NPCs/eon_jabu_quest.asm"\n'
            if enable_jabu
            else ""
        )
        asm_path.write_text(
            f"""lorom
!LOG_SPRITES = 0
!LOG_DUNGEON = 0
!DISABLE_ITEMS = 0
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
incsrc "Core/structs.asm"
incsrc "Core/ram.asm"

namespace Oracle
{{
incsrc "Core/link.asm"
incsrc "{sram_override}"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

Sprite_CheckActive = $06E400
FOUNDRINGS         = $7EF3A1
MAGICRINGS         = $7EF3A2
AbyssGbc_RemapBg   = $2CF800
EonJabu_Sheet      = $6BA800
EonJabu_Sheet5     = $6BB000

; Stubs for engine routines
org $008781
JumpTableLocal_Impl:
{{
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
}}

; Sprite_ShowSolicitedMessageIfPlayerFacing ($05E1A7):
; Simulates Sprite_SetupHitBox (!Hitbox = $0D) clobbering DP $04-$09 on every call,
; and records $1CF0/$1CF1 + Carry=1 only when $7E1FF9 != 0 (talk accepted).
org $05E1A7
  PHA
  LDA.b #$A4 : STA.b $04
  LDA.b #$A5 : STA.b $05
  LDA.b #$A6 : STA.b $06
  LDA.b #$A7 : STA.b $07
  LDA.b #$A8 : STA.b $08
  LDA.b #$A9 : STA.b $09
  PLA
  PHA
  LDA.l $7E1FF9 : BNE .accept
    PLA
    CLC
    RTL
  .accept
  PLA
  STA.w $1CF0
  STY.w $1CF1
  SEC
  RTL

org $05E219 : STA.w $1CF0 : STY.w $1CF1 : RTL ; Sprite_ShowMessageUnconditional
org $06E400 : LDA.l $7E1FFD : BNE + : SEC : RTL : + CLC : RTL ; Sprite_CheckActive
org $06E416 : PHP : REP #$20 : LDA.w #$0040 : STA.b $00 : LDA.w #$0050 : STA.b $02 : LDA.w #$0800 : STA.b $90 : LDA.w #$0A20 : STA.b $92 : STZ.b $0F : PLP : RTL
org $06F129 : LDA.w $1FF8 : LSR : RTL
org $06F864 : RTL ; Sprite_OAM_AllocateDeferToPlayer
org $0791B9 : RTL ; Link_CancelDash
org $07F4D0 : CLC : RTL ; CheckIfLinkIsBusy
org $0DBA71 : LDA.l $7E1FFA : RTL ; GetRandomInt (deterministic test seed)
org $1BC97C : STA.l $7E2000, X : RTL ; Overworld_DrawMap16_Persist
org $1EF4F3 : RTL ; Sprite_PlayerCantPassThrough
org $058008 : RTL ; Sprite_SpawnSparkleGarnish
org $30FE90 : AbyssIntro_ReturnHome_Step: RTL

; Real Core/progression.asm (GetCrystalCount, UpdateMapIcon, SelectReactionMessage)
incsrc "Core/progression.asm"

; Real Bank $30 sprite table + Maku Tree + MagicRing_GrantUnfound
org $308000
incsrc "Core/sprite_new_table.asm"
incsrc "Sprites/NPCs/maku_tree.asm"

MagicRing_GrantUnfound:
{{
{grant_unfound_body}
}}

{jabu_inc}

; Real Bank $2C Eon Zora Elder
org $2C8000
incsrc "Sprites/NPCs/eon_zora_elder.asm"
}}
""",
            encoding="utf-8",
        )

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
            raise AssertionError(f"asar failed (enable_jabu={enable_jabu}):\n{proc.stdout}\n{proc.stderr}")
        return rom_path.read_bytes(), _parse_sym(sym_path)


def _run_jsl(
    f: Fixture,
    addr: int,
    *,
    a: int = 0,
    x: int = 0,
    y: int = 0,
    db: int = 0x30,
    m16: bool = False,
    x16: bool = False,
    max_steps: int = 30000,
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


def _run_jsr_as_long(f: Fixture, addr: int, *, x: int = 0, db: int = 0x2C) -> None:
    """Invoke a same-bank JSR routine in `db` using a $6FFF RTS return ($7000 stop sentinel)."""
    bank = (addr >> 16) & 0xFF
    p = f.cpu
    p.k = bank
    p.pc = addr & 0xFFFF
    p.x = x & 0xFF
    p.y = 0
    p.a = 0
    p.db = db
    p.dp = 0x0000
    p.e = False
    p.mf = True
    p.xf = True
    p.c = False
    sp0 = p.sp
    f.put(p.sp, 0x6F)
    f.put(p.sp - 1, 0xFF)
    p.sp -= 2
    for _ in range(30000):
        if p.pc == 0x7000 and p.k == bank:
            assert p.sp == sp0, f"Stack imbalance: {p.sp:#x} != {sp0:#x}"
            assert not f.bad_writes, f"Bad writes: {f.bad_writes}"
            return
        f.lib.cpu_runOpcode(f.p)
    raise AssertionError(f"Instruction limit at ${p.k:02X}:{p.pc:04X}")


class Mq09HubNpcsCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        lakesnes = _cache_find_lakesnes(root=ROOT, required=True)
        assert lakesnes is not None
        cls.lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        assert cls.lib is not None
        cls.rom_jabu, cls.labels_jabu = _build_fixture(enable_jabu=True)
        cls.rom_nojabu, cls.labels_nojabu = _build_fixture(enable_jabu=False)

    def _fresh(self, *, jabu: bool = True) -> Fixture:
        rom = self.rom_jabu if jabu else self.rom_nojabu
        labels = self.labels_jabu if jabu else self.labels_nojabu
        f = Fixture(self.lib, rom, labels)
        self.addCleanup(f.close)
        f.put(0x7E1FFD, 0x00)  # Sprite_CheckActive -> C=1
        f.put(0x7E1FF9, 0x01)  # accept solicited message
        f.word(0x90, 0x0800)
        f.word(0x92, 0x0A20)
        return f

    # ------------------------------------------------------------------
    # 1. MakuTree_HasMetLink ($01CA -> !Story_PendantQuest)
    # ------------------------------------------------------------------
    def test_maku_tree_7_crystals_latches_pendant_quest_despite_hitbox_dp_clobber(self) -> None:
        f = self._fresh(jabu=True)
        crystals = f.addr("Crystals")
        maku_quest = f.addr("MakuTreeQuest")
        oosprog = f.addr("OOSPROG")
        map_icon = f.addr("MapIcon")

        f.put(0x1B, 0)          # outdoors
        f.put(0x8A, 0x2A)       # Maku Tree area (not Girl Maku $5A)
        f.put(crystals, 0x7F)   # 7 crystals -> message $01CA
        f.put(maku_quest, 0x01) # already met Link
        f.put(oosprog, 0x00)
        f.put(0x0D80 + 2, 3)    # HasMetLink

        _run_jsl(f, f.addr("Sprite_MakuTree_Long"), x=2, db=0x30)

        # Verify DP $05/$06/$07 were indeed overwritten by Sprite_SetupHitBox simulation
        self.assertEqual((f.get(0x05), f.get(0x06), f.get(0x07)), (0xA5, 0xA6, 0xA7))
        self.assertEqual(f.get(0x1CF0) | (f.get(0x1CF1) << 8), 0x01CA)
        self.assertEqual(f.get(oosprog) & 0x04, 0x04, "!Story_PendantQuest must latch on $01CA")
        self.assertEqual(f.get(oosprog) & 0x02, 0x02, "Hall of Secrets flag must latch")
        self.assertEqual(f.get(map_icon), 8)

    def test_maku_tree_8_essences_already_seeded_latches_pendant_quest(self) -> None:
        f = self._fresh(jabu=True)
        f.put(0x1B, 0)
        f.put(0x8A, 0x2A)
        f.put(f.addr("Crystals"), 0xFF)       # 8 essences (7 legacy bits + bit 7)
        f.put(f.addr("MakuTreeQuest"), 0x03)  # Met + Maku Seed already granted
        f.put(f.addr("OOSPROG"), 0x00)
        f.put(0x0D80 + 2, 3)

        _run_jsl(f, f.addr("Sprite_MakuTree_Long"), x=2, db=0x30)

        self.assertEqual(f.get(0x1CF0) | (f.get(0x1CF1) << 8), 0x01CA)
        self.assertEqual(f.get(f.addr("OOSPROG")) & 0x04, 0x04)

    def test_maku_tree_under_7_crystals_or_unsolicited_does_not_latch_pendant_quest(self) -> None:
        for crystals_val, expected_msg in ((0x00, 0x0022), (0x02, 0x01C5), (0x07, 0x01C6), (0x1F, 0x01C7), (0x3F, 0x01C7)):
            with self.subTest(crystals=hex(crystals_val)):
                f = self._fresh(jabu=True)
                f.put(0x1B, 0)
                f.put(0x8A, 0x2A)
                f.put(f.addr("Crystals"), crystals_val)
                f.put(f.addr("MakuTreeQuest"), 0x01)
                f.put(f.addr("OOSPROG"), 0x00)
                f.put(0x0D80 + 2, 3)

                _run_jsl(f, f.addr("Sprite_MakuTree_Long"), x=2, db=0x30)

                self.assertEqual(f.get(0x1CF0) | (f.get(0x1CF1) << 8), expected_msg)
                self.assertEqual(f.get(f.addr("OOSPROG")) & 0x04, 0x00)

        # Unsolicited with 7 crystals and stale $1CF0/$1CF1 == $01CA must NOT latch
        f = self._fresh(jabu=True)
        f.put(0x1B, 0)
        f.put(0x8A, 0x2A)
        f.put(f.addr("Crystals"), 0x7F)
        f.put(f.addr("MakuTreeQuest"), 0x01)
        f.put(f.addr("OOSPROG"), 0x00)
        f.put(0x0D80 + 2, 3)
        f.put(0x1CF0, 0xCA)
        f.put(0x1CF1, 0x01)
        f.put(0x7E1FF9, 0x00)  # do not accept talk

        _run_jsl(f, f.addr("Sprite_MakuTree_Long"), x=2, db=0x30)
        self.assertEqual(f.get(f.addr("OOSPROG")) & 0x04, 0x00)

    # ------------------------------------------------------------------
    # 2. EonZoraElder dispatch + non-village SprAction preservation
    # ------------------------------------------------------------------
    @staticmethod
    def _set_pos(f: Fixture, slot: int, x: int, y: int) -> None:
        f.put(0x0D30 + slot, (x >> 8) & 0xFF)
        f.put(0x0D10 + slot, x & 0xFF)
        f.put(0x0D20 + slot, (y >> 8) & 0xFF)
        f.put(0x0D00 + slot, y & 0xFF)

    def test_eon_zora_elder_village_jabu_syncs_action_and_talk(self) -> None:
        cases = [
            # (initial_quest, expected_action, expected_msg, expected_quest_after)
            (0x00, 0, 0x0235, 0x00),
            (0xA1, 2, 0x0236, 0xA2),  # Heard -> accepts errand -> immediately transitions to WithRod(2)
            (0xA2, 2, 0x0236, 0xA2),
            (0xA3, 2, 0x0237, 0xA3),
            (0xA4, 1, 0x0238, 0xA4),
        ]
        for q_in, exp_action, exp_msg, q_out in cases:
            with self.subTest(quest=hex(q_in)):
                f = self._fresh(jabu=True)
                f.put(0x1B, 0)
                f.put(0x8A, 0x7D)
                f.put(0x0E30 + 2, 1)
                self._set_pos(f, 2, 0x0B40, 0x0E80)
                f.put(f.addr("EonJabuQuest"), q_in)
                f.put(0x0D80 + 2, 0)

                _run_jsr_as_long(f, f.addr("Sprite_EonZoraElder_Main"), x=2, db=0x2C)

                self.assertEqual(f.get(0x0D80 + 2), exp_action)
                self.assertEqual(f.get(0x1CF0) | (f.get(0x1CF1) << 8), exp_msg)
                self.assertEqual(f.get(f.addr("EonJabuQuest")), q_out)

        # When talk is NOT accepted at !JabuHeard ($A1), action stays Surprised (1)
        f = self._fresh(jabu=True)
        f.put(0x1B, 0)
        f.put(0x8A, 0x7D)
        f.put(0x0E30 + 2, 1)
        self._set_pos(f, 2, 0x0B40, 0x0E80)
        f.put(f.addr("EonJabuQuest"), 0xA1)
        f.put(0x7E1FF9, 0x00)
        _run_jsr_as_long(f, f.addr("Sprite_EonZoraElder_Main"), x=2, db=0x2C)
        self.assertEqual(f.get(0x0D80 + 2), 1)
        self.assertEqual(f.get(f.addr("EonJabuQuest")), 0xA1)

    def test_eon_zora_elder_non_village_preserves_spr_action(self) -> None:
        non_village_placements = [
            ("ow_40", 0, 0x40, 0x0B40, 0x0E80),
            ("ow_7d_wrong_x", 0, 0x7D, 0x0B00, 0x0E80),
            ("ow_7d_wrong_y", 0, 0x7D, 0x0B40, 0x0E40),
            ("indoors_7d", 1, 0x7D, 0x0B40, 0x0E80),
        ]
        for jabu in (True, False):
            for label, ind, area, x_pos, y_pos in non_village_placements:
                for action in (0, 1, 2):
                    with self.subTest(jabu=jabu, placement=label, action=action):
                        f = self._fresh(jabu=jabu)
                        f.put(0x1B, ind)
                        f.put(0x8A, area)
                        f.put(0x0E30 + 1, 1)
                        self._set_pos(f, 1, x_pos, y_pos)
                        f.put(0x0D80 + 1, action)
                        f.put(f.addr("EonJabuQuest"), 0xA2)
                        f.put(f.addr("Pendants"), 0x00)
                        f.put(0x1CF0, 0x00)
                        f.put(0x1CF1, 0x00)

                        _run_jsr_as_long(f, f.addr("Sprite_EonZoraElder_Main"), x=1, db=0x2C)

                        self.assertEqual(f.get(0x0D80 + 1), action)
                        self.assertEqual(f.get(0x1CF0) | (f.get(0x1CF1) << 8), 0x0000)

    def test_eon_zora_elder_nojabu_shrine_guide_all_pendant_states(self) -> None:
        # !Pendant_Wisdom=$01, !Pendant_Power=$02, !Pendant_Courage=$04
        cases = [
            (0x00, 0x01AB),  # missing Power
            (0x02, 0x01AC),  # has Power, missing Wisdom
            (0x03, 0x01BD),  # has Power + Wisdom, missing Courage
            (0x07, 0x01AF),  # all 3 pendants collected -> Quest Hint (non-silent)
        ]
        for pendants_val, exp_msg in cases:
            with self.subTest(pendants=hex(pendants_val)):
                f = self._fresh(jabu=False)
                f.put(0x1B, 0)
                f.put(0x8A, 0x7D)
                f.put(0x0E30 + 2, 1)
                self._set_pos(f, 2, 0x0B40, 0x0E80)
                f.put(0x0D80 + 2, 2)  # cleared to Idle(0) on village placement in no-Jabu mode
                f.put(f.addr("Pendants"), pendants_val)

                _run_jsr_as_long(f, f.addr("Sprite_EonZoraElder_Main"), x=2, db=0x2C)

                self.assertEqual(f.get(0x0D80 + 2), 0)
                self.assertEqual(f.get(0x1CF0) | (f.get(0x1CF1) << 8), exp_msg)

    # ------------------------------------------------------------------
    # 3. MagicRing_GrantUnfound (Items/magic_rings.asm)
    # ------------------------------------------------------------------
    def test_magic_ring_grant_unfound_grants_refuses_and_picks_remaining(self) -> None:
        # 1. Fresh state: grants 1 unfound ring bit, preserves X/Y, Carry=1
        f = self._fresh(jabu=True)
        found = f.addr("FOUNDRINGS")
        magic = f.addr("MAGICRINGS")
        fn = f.addr("MagicRing_GrantUnfound")
        f.put(found, 0x00)
        f.put(magic, 0x00)
        f.put(0x7E1FFA, 2)  # GetRandomInt -> pick index 2
        _run_jsl(f, fn, x=0x05, y=0x09, db=0x30)
        self.assertTrue(f.cpu.c)
        self.assertEqual((f.cpu.x, f.cpu.y), (0x05, 0x09))
        granted = f.get(found)
        self.assertEqual(bin(granted & 0x3F).count("1"), 1)
        self.assertEqual(granted, 0x04)

        # 2. Unappraised ring waiting in FOUNDRINGS -> refuses (Carry=0)
        f.put(0x7E1FFA, 0)
        _run_jsl(f, fn, x=0x05, y=0x09, db=0x30)
        self.assertFalse(f.cpu.c)
        self.assertEqual(f.get(found), granted)

        # 3. Only bit $08 unowned -> deterministic pick grants $08
        f.put(found, 0x00)
        f.put(magic, 0x37)  # bits 0,1,2,4,5 owned; bit 3 ($08) missing
        f.put(0x7E1FFA, 0x17)
        _run_jsl(f, fn, x=0x03, y=0x07, db=0x30)
        self.assertTrue(f.cpu.c)
        self.assertEqual(f.get(found), 0x08)

        # 4. All 6 legacy rings owned -> refuses (Carry=0), FOUNDRINGS stays 0
        f.put(found, 0x00)
        f.put(magic, 0x3F)
        _run_jsl(f, fn, x=0x03, y=0x07, db=0x30)
        self.assertFalse(f.cpu.c)
        self.assertEqual(f.get(found), 0x00)


if __name__ == "__main__":
    unittest.main(verbosity=2)
