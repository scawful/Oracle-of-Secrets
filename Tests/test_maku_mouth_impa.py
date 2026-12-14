#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for Slice 1:
  - GladeAmbush_TickCameraPan_Long
  - Old Maku Tree SW $80 smooth camera pan up -> $20 -> mouth-open overlay ($04C6=6) -> pan down
  - Old Maku Tree SW $80 sealed mouth before $20, open persistence after $20, and revisit pan
  - Hall of Secrets Impa (Zelda_AtSanctuary $05EE15 hook) progression dispatch + Impa_SetSpawnPointFlag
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


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+([A-Za-z0-9_.:]+)$", line.strip())
        if m:
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def _run_jsl(
    f: Fixture,
    addr: int,
    *,
    a: int = 0,
    x: int = 0,
    y: int = 0,
    db: int = 0x30,
    max_steps: int = 40000,
) -> None:
    p = f.cpu
    p.k = (addr >> 16) & 0xFF
    p.pc = addr & 0xFFFF
    p.a = a & 0xFF
    p.x = x & 0xFF
    p.y = y & 0xFF
    p.db = db
    p.dp = 0x0000
    p.e = False
    p.mf = True
    p.xf = True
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


def _build_fixture() -> tuple[bytes, dict[str, int]]:
    with tempfile.TemporaryDirectory(prefix="oos-maku-impa-test-") as td:
        tmp = Path(td)
        rom_path = tmp / "fixture.sfc"
        asm_path = tmp / "fixture.asm"
        sym_path = tmp / "fixture.sym"

        buf = bytearray(0x400000)

        def put_bytes(snes: int, raw: bytes) -> None:
            pc = _snes_to_pc(snes)
            buf[pc:pc + len(raw)] = raw

        # Vanilla preimages checked by asserts in overlays.asm and impa.asm
        put_bytes(0x1BCAC4, bytes.fromhex("8D E4 02 8D C1 0F 8D 10 07 3A 0A AA FC BA CA 6B"))
        # $079657: LinkState_Swimming .not_diving STZ.b $3A : STZ.b $3C (overlays.asm:1663)
        put_bytes(0x079657, bytes.fromhex("64 3A 64 3C"))
        put_bytes(0x05ED50, bytes.fromhex("A9 01 8F CC F3 7E"))
        # Vanilla Zelda_AtSanctuary ($05EE0C..$05EE4A)
        put_bytes(
            0x05EE0C,
            bytes.fromhex(
                "20 3F F9 98 49 03 9D B0 0E"  # $05EE0C: JSR face, TYA, EOR #3, STA SprMiscE,X
                "A0 00 AF 74 F3 7E 29 07"     # $05EE15: LDY #0, LDA $7EF374, AND #7
                "C9 07 D0 04 A0 02 80 0A"     # $05EE1D..$05EE24
                "AF C7 F3 7E C9 03 90 02 A0 01"  # $05EE25..$05EE2E
                "B9 06 EE EB B9 09 EE A8 EB"  # $05EE2F..$05EE37
                "22 A7 E1 05 90 0C"           # $05EE38: JSL Sprite_ShowSolicitedMessage, BCC .exit
                "9D E0 0D 9D B0 0E"           # $05EE3E: STA SprMiscC,X : STA SprMiscE,X
                "A9 A0 8F 72 F3 7E"           # $05EE44: LDA #$A0 : STA $7EF372
                "60"                          # $05EE4A: RTS
            ),
        )
        # Stub Sprite_DirectionToFaceLink_Bank05 at $05F93F -> LDY #$02 : RTS
        put_bytes(0x05F93F, bytes.fromhex("A0 02 60"))
        # ShakeScreen table at $01C961/$01C965
        put_bytes(0x01C961, bytes.fromhex("02 00 FE FF 01 00 FF FF"))
        rom_path.write_bytes(buf)

        asm_path.write_text(
            """lorom
!LOG_SPRITES = 0
!LOG_OVERWORLD = 0
!DISABLE_SPRITES = 0
!ENABLE_D8_FARORE_GRAPHICS = 0
!SPECIAL_OVERWORLD_NATIVE = 0

incsrc "Util/macros.asm"
incsrc "Config/module_flags.asm"
!ENABLE_D8_FARORE_GRAPHICS = 0
!SPECIAL_OVERWORLD_NATIVE = 0
incsrc "Core/structs.asm"
incsrc "Core/ram.asm"

namespace Oracle
{
incsrc "Core/link.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

Sprite_CheckActive = $06E400
InCutScene = $7E0730

; JumpTableLocal stub
org $008781
JumpTableLocal_Impl:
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

; Stub Sprite_ShowSolicitedMessage ($05E1A7): accepts when $7E1FF9 != 0
org $05E1A7
  PHA
  LDA.l $7E1FF9 : BNE .accept
    PLA : CLC : RTL
  .accept
  PLA
  STA.w $1CF0
  STY.w $1CF1
  SEC
  RTL

org $05E219 : STA.w $1CF0 : STY.w $1CF1 : RTL ; Sprite_ShowMessageUnconditional
org $06E400 : LDA.l $7E1FFD : BNE + : SEC : RTL : + CLC : RTL ; Sprite_CheckActive
org $06E416 : RTL ; Sprite_PrepOamCoord
org $06DC5C : RTL ; SpriteDraw_Shadow_custom_long
org $06F864 : RTL ; Sprite_OAM_AllocateDeferToPlayer
org $0791B9 : RTL ; Link_CancelDash
org $07F4D0 : CLC : RTL ; CheckIfLinkIsBusy
org $099EFC : RTL ; Follower_Initialize
org $0FFDAA : RTL ; Interface_PrepAndDisplayMessage
org $1BC97C : STA.l $7E2000, X : RTL ; Overworld_DrawMap16_Persist
org $1EF4F3 : RTL ; Sprite_PlayerCantPassThrough
org $30FE90 : AbyssIntro_ReturnHome_Step: RTL
org $30FE94 : Sprite_HyruleDream_Prep: RTS
org $30FE95 : Sprite_HyruleDream_Draw: RTS
org $30FE96 : Sprite_HyruleDream_Main: RTS
org $30FE98 : Sprite_MoveVert: RTL
org $30FE9A : GanondorfKeep_IsWon: CLC : RTL ; Overworld/ganondorf_keep_gate.asm (overlays.asm:1162)

; Wrapper to invoke vanilla Zelda_AtSanctuary ($05EE0C) via JSL
org $05FF00
Call_Zelda_AtSanctuary_Long:
  PHB : PHK : PLB
  JSR $EE0C
  PLB
  RTL

incsrc "Core/progression.asm"

org $348000
pushpc
incsrc "Overworld/overlays.asm"

org $308000
incsrc "Core/sprite_new_table.asm"
incsrc "Sprites/NPCs/farore.asm"
incsrc "Sprites/NPCs/maku_tree.asm"

org $318000
incsrc "Sprites/NPCs/impa.asm"
}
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
            raise AssertionError(f"asar failed:\n{proc.stdout}\n{proc.stderr}")
        return rom_path.read_bytes(), _parse_sym(sym_path)


class MakuMouthImpaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        lakesnes = _cache_find_lakesnes(root=ROOT, required=True)
        assert lakesnes is not None
        cls.lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        assert cls.lib is not None
        cls.rom, cls.labels = _build_fixture()

    def _fresh(self) -> Fixture:
        f = Fixture(self.lib, self.rom, self.labels)
        self.addCleanup(f.close)
        f.put(0x7E1FFD, 0x00)  # Sprite_CheckActive -> C=1
        f.put(0x7E1FF9, 0x01)  # Solicited message accepted
        return f

    def _rd16(self, f: Fixture, addr: int) -> int:
        return f.get(addr) | (f.get(addr + 1) << 8)

    def test_camera_pan_decoupled_and_full_maku_mouth_flow(self) -> None:
        f = self._fresh()
        pan_fn = self.labels["Oracle_GladeAmbush_TickCameraPan_Long"]
        maku_prep = self.labels["Oracle_Sprite_MakuTree_Prep"]
        maku_long = self.labels["Oracle_Sprite_MakuTree_Long"]
        ent_anim = 0x1BCAC4
        slot = 3

        # SW $80 outdoors, Link approaching Old Maku (96, 192) from (112, 212)
        f.put(0x10, 0x09)
        f.put(0x11, 0x00)
        f.put(0x1B, 0x00)
        f.put(0x8A, 0x80)
        f.put(0x8C, 0x97)
        f.word(0x0600, 0x0000)
        f.word(0x0602, 0x0120)
        f.word(0xE8, 0x0078)
        f.word(0x061A, 0x00FC)
        f.word(0x0618, 0x00FE)
        f.word(0x22, 0x0070)  # Link X = 112
        f.word(0x20, 0x00D4)  # Link Y = 212
        f.put(0x0D10 + slot, 0x60)  # SprX = 96
        f.put(0x0D30 + slot, 0x00)
        f.put(0x0D00 + slot, 0xC0)  # SprY = 192
        f.put(0x0D20 + slot, 0x00)
        # Base ROM initially has open mouth tiles
        f.word(0x7E258E, 0x0CCC)
        f.word(0x7E2590, 0x0CCD)
        f.word(0x7E260E, 0x0CCE)
        f.word(0x7E2610, 0x0CD5)
        f.put(0x7EF3D4, 0x00)  # MakuTreeQuest = 0
        f.put(0x7EF300, 0x01)  # KydrogFaroreRemoved = 1 (bit $20 still clear)

        # 1. Prep seals mouth doorway on SW $80
        _run_jsl(f, maku_prep, x=slot, db=0x30)
        self.assertEqual(self._rd16(f, 0x7E258E), 0x0C02)
        self.assertEqual(self._rd16(f, 0x7E2590), 0x0C00)
        self.assertEqual(self._rd16(f, 0x7E260E), 0x0C03)
        self.assertEqual(self._rd16(f, 0x7E2610), 0x0C07)

        # 2. Handler -> MeetLink -> StartCameraPanUp (Action 4)
        f.put(0x14, 0x00)
        _run_jsl(f, maku_long, x=slot, db=0x30)  # Action 0 -> 1
        self.assertEqual(f.get(0x0D80 + slot), 1)
        _run_jsl(f, maku_long, x=slot, db=0x30)  # Action 1 -> 4
        self.assertEqual(f.get(0x0D80 + slot), 4)
        self.assertEqual(f.get(0x7E02B9), 0x1A)  # GladeCameraTargetY = $1A ($0034)
        self.assertEqual(f.get(0x02E4), 0x01)
        self.assertEqual(f.get(0x0FFC), 0x01)

        # 3. Tick camera pan until arrival at $0034, then Maku opens msg $023E
        for _ in range(45):
            _run_jsl(f, pan_fn, db=0x02)
            _run_jsl(f, maku_long, x=slot, db=0x30)
            if f.get(0x0D80 + slot) == 5:
                break
        self.assertEqual(self._rd16(f, 0xE8), 0x0034)
        self.assertEqual(f.get(0x0D80 + slot), 5)
        self.assertEqual(self._rd16(f, 0x1CF0), 0x023E)

        # 4. Dialogue closes (back in Module $09) -> MakuTree_AfterDialogue arms $04C6 = 6
        _run_jsl(f, maku_long, x=slot, db=0x30)
        self.assertEqual(f.get(0x0D80 + slot), 6)
        self.assertEqual(f.get(0x04C6), 0x06)
        self.assertEqual(f.get(0x7EF3D4) & 0x01, 0x01)
        self.assertEqual(f.get(0x7EF3C7), 0x01)
        self.assertEqual(f.get(0x7EF3D6) & 0x02, 0x02)

        # 5. Drive Overworld_AnimateEntrance ($04C6 = 6) to completion
        sfx_seen: list[int] = []
        for _ in range(120):
            ov = f.get(0x04C6)
            if ov == 0:
                break
            f.put(0x012F, 0x00)
            _run_jsl(f, ent_anim, a=ov, db=0x02)
            if f.get(0x012F):
                sfx_seen.append(f.get(0x012F))
        self.assertEqual(f.get(0x04C6), 0x00, "Overlay 6 must terminate cleanly")
        self.assertEqual(sfx_seen, [0x07, 0x16, 0x1B])
        self.assertEqual(self._rd16(f, 0x7E258E), 0x0CCC)
        self.assertEqual(self._rd16(f, 0x7E2590), 0x0CCD)
        self.assertEqual(self._rd16(f, 0x7E260E), 0x0CCE)
        self.assertEqual(self._rd16(f, 0x7E2610), 0x0CD5)
        self.assertEqual(f.get(0x7EF300) & 0x21, 0x21, "Bit $20 persisted without clobbering bit $01")
        self.assertEqual(self._rd16(f, 0x011A), 0x0000)
        self.assertEqual(self._rd16(f, 0x011C), 0x0000)

        # 6. WaitMouthOpen -> PanBackToLink eases camera back to $0078 and unlocks Link
        _run_jsl(f, maku_long, x=slot, db=0x30)
        self.assertEqual(f.get(0x0D80 + slot), 7)
        for _ in range(45):
            _run_jsl(f, pan_fn, db=0x02)
            _run_jsl(f, maku_long, x=slot, db=0x30)
            if f.get(0x0D80 + slot) == 3:
                break
        self.assertEqual(self._rd16(f, 0xE8), 0x0078)
        self.assertEqual(f.get(0x7E02B9), 0x00)
        self.assertEqual(f.get(0x02E4), 0x00)
        self.assertEqual(f.get(0x0FFC), 0x00)
        self.assertEqual(f.get(0x0D80 + slot), 3)

        # 7. Revisit talk on SW $80 (1 crystal -> $01C5): pans up, opens $01C5, pans down, NO overlay replay
        f.put(0x7EF37A, 0x02)  # 1 crystal (D1)
        f.put(0x2F, 0x00)      # facing north
        f.put(0xF6, 0x80)      # A pressed
        _run_jsl(f, maku_long, x=slot, db=0x30)
        f.put(0xF6, 0x00)
        self.assertEqual(f.get(0x0D80 + slot), 4)
        for _ in range(45):
            _run_jsl(f, pan_fn, db=0x02)
            _run_jsl(f, maku_long, x=slot, db=0x30)
            if f.get(0x0D80 + slot) == 5:
                break
        self.assertEqual(self._rd16(f, 0x1CF0), 0x01C5)
        _run_jsl(f, maku_long, x=slot, db=0x30)
        self.assertEqual(f.get(0x04C6), 0x00, "Revisit must not replay mouth-open overlay")
        self.assertEqual(f.get(0x0D80 + slot), 7)
        for _ in range(45):
            _run_jsl(f, pan_fn, db=0x02)
            _run_jsl(f, maku_long, x=slot, db=0x30)
            if f.get(0x0D80 + slot) == 3:
                break
        self.assertEqual(self._rd16(f, 0xE8), 0x0078)
        self.assertEqual(f.get(0x02E4), 0x00)

    def test_impa_sanctuary_progression_and_spawn_flag(self) -> None:
        call_sanctuary = self.labels["Oracle_Call_Zelda_AtSanctuary_Long"]
        cases = [
            (0x00, 0x0240),  # 0 essences: Toadstool Woods / Mushroom Grotto
            (0x02, 0x0241),  # 1 essence:  post-D1 Ranch & Magic Powder
            (0x12, 0x0242),  # 2 essences: post-D2 Castle
            (0x52, 0x0243),  # 3 essences: post-D3 Docks / Zora
            (0x72, 0x0244),  # 4 essences: post-D4 Glacia
            (0x76, 0x0245),  # 5 essences: post-D5 Goron Mines
            (0x77, 0x0246),  # 6 essences: post-D6 Dragon Ship
            (0x7F, 0x0247),  # 7 essences: endgame Master Sword / Shrines
        ]
        for crystals, expected_msg in cases:
            with self.subTest(crystals=hex(crystals)):
                f = self._fresh()
                slot = 4
                f.put(0x7EF37A, crystals)
                f.put(0x7EF372, 0x00)
                f.put(0x7EF3D6, 0x02)
                _run_jsl(f, call_sanctuary, x=slot, db=0x05)
                self.assertEqual(self._rd16(f, 0x1CF0), expected_msg)
                self.assertEqual(f.get(0x7EF372), 0xA0, "Vanilla sanctuary spawn byte preserved")
                self.assertEqual(f.get(0x7EF3D6) & 0x04, 0x04, "Impa_SetSpawnPointFlag ($7EF3D6 |= $04) preserved")
                self.assertEqual(f.get(0x7EF3D6) & 0x02, 0x02, "Prior OOSPROG bits preserved")

    def test_girl_maku_pre_vs_post_sword_and_face_anim(self) -> None:
        maku_src = (ROOT / "Sprites/NPCs/maku_tree.asm").read_text(encoding="utf-8")
        self.assertIn("!GirlMaku_MsgIntro", maku_src)
        self.assertIn("!GirlMaku_MsgReturnEssences", maku_src)
        self.assertIn(
            "The eight Essences keep the Abyss sealed. Their light is fading.",
            maku_src,
        )
        maku_long = self.labels["Oracle_Sprite_MakuTree_Long"]
        slot = 2

        # Pre-Sword on Abyss $5A: shows !GirlMaku_MsgIntro ($0233), does NOT arm return warp (SprMiscE == 0)
        f = self._fresh()
        f.put(0x1B, 0x00)
        f.put(0x8A, 0x5A)
        f.put(0x7EF3CA, 0x40)      # SavedWorld = Abyss ($40)
        f.put(0x7EF359, 0x00)      # Sword = 0 (pre-Sword)
        f.put(0x0D10 + slot, 0x80) # SprX = $0080
        f.put(0x0D30 + slot, 0x00)
        f.put(0x0D00 + slot, 0x80) # SprY = $0080
        f.put(0x0D20 + slot, 0x00)
        f.put(0x22, 0x78); f.put(0x23, 0x00) # Link right in front of Girl Maku talk pad
        f.put(0x20, 0x80); f.put(0x21, 0x00)
        f.put(0xF6, 0x80)          # A pressed
        _run_jsl(f, maku_long, x=slot, db=0x30)
        self.assertEqual(self._rd16(f, 0x1CF0), 0x0233)
        self.assertEqual(f.get(0x0EB0 + slot), 0x00, "Pre-Sword must not arm return warp")

        # Post-Sword on Abyss $5A: shows !GirlMaku_MsgReturnEssences ($023D) AND arms SprMiscE = 1
        f2 = self._fresh()
        f2.put(0x1B, 0x00)
        f2.put(0x8A, 0x5A)
        f2.put(0x7EF3CA, 0x40)      # SavedWorld = Abyss ($40)
        f2.put(0x7EF359, 0x01)      # Sword = 1 (post-Sword)
        f2.put(0x0D10 + slot, 0x80)
        f2.put(0x0D30 + slot, 0x00)
        f2.put(0x0D00 + slot, 0x80)
        f2.put(0x0D20 + slot, 0x00)
        f2.put(0x22, 0x78); f2.put(0x23, 0x00)
        f2.put(0x20, 0x80); f2.put(0x21, 0x00)
        f2.put(0xF6, 0x80)
        _run_jsl(f2, maku_long, x=slot, db=0x30)
        self.assertEqual(self._rd16(f2, 0x1CF0), 0x023D)
        self.assertEqual(f2.get(0x0EB0 + slot), 0x01, "Post-Sword with Abyss lock must arm return warp")

    def test_gust_jar_4d_vs_switch_hook_50_oosi_no_collision(self) -> None:
        import json
        reg = json.loads((ROOT / "Data/items/extended_receipts.json").read_text(encoding="utf-8"))
        by_id = {int(r["id"], 16): r for r in reg["receipts"]}
        self.assertEqual(by_id[0x4D]["symbol"], "GustJar")
        self.assertEqual(by_id[0x4D]["sram_symbol"], "GustJarOwned")
        self.assertEqual(int(by_id[0x4D]["message_id"], 16), 0x023F)
        self.assertEqual(by_id[0x4D]["prop"], 4)
        self.assertEqual(by_id[0x4D]["gfx_kind"], "raw_4bpp")
        self.assertEqual(by_id[0x4D]["gfx_source"], "Data/graphics/items/gust_jar_world.4bpp")
        self.assertEqual(by_id[0x4D]["gfx_offset"], 384)
        self.assertEqual(by_id[0x50]["symbol"], "SwitchHookCol21")
        self.assertEqual(int(by_id[0x50]["message_id"], 16), 0x021A)

        gust_art = (ROOT / "Data/graphics/items/gust_jar_world.4bpp").read_bytes()[384:512]
        switch_art = (ROOT / "Data/graphics/items/switch_hook_receipt.4bpp").read_bytes()
        self.assertEqual(len(gust_art), 128)
        self.assertNotEqual(gust_art, switch_art, "Gust Jar $4D art must not equal legacy Switch Hook art")


if __name__ == "__main__":
    unittest.main()
