#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes) + Asset + Stager Verification for:
  1. Magic-Powdered Chicken ($0B -> $3D Subtype=$01) Literal 1:1 Minish Cap Malon:
       - Indoor Slot-1 NMI streaming in Room $108 (never canceled by WaywardTravel_Tick!)
       - Pack 3 coherence on OW $00 midday beside Talon & Ranch Dairy Hand (zero pack thrash!)
       - Pack 0 coherence on OW $00 morning/night beside Milk Cart
       - Directional Link-facing (Front / Side Left / Side Right H-flip) + post-reveal talk & mask chimes
       - Negative controls: $3D Subtype=$00 (Wayward Richard Lady) & $3C (Ranch Boy) untouched!
  2. Developed Toto / Lon Lon Ranch Cast (OW $00, Room $101 Farmhouse/Milk Shed, Room $108):
       - Pack 3 (`ranch_mc_cast.4bpp`, Bank $6B, 2,048 B) bit-exact 8-stage NMI streaming
       - Literal 1:1 MC Ranch Dairy Hand ($30 Sub $12) OAM, Day/Night demeanor & mask reactions
       - Room $101 Farmhouse ($3F) & Milk Shed ($3E) cure/shift gating + zero-duplicate spawning
       - OW $00 Cuccos ($0B) protected from WaywardTravel_ThinRoadEnemies
       - Reversible ROM stager (`Scripts/Proposals/stage_ranch_npcs.py`) guardrails & CAS revert
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "Scripts/Generate") not in sys.path:
    sys.path.insert(0, str(ROOT / "Scripts/Generate"))
if str(ROOT / "Scripts/Proposals") not in sys.path:
    sys.path.insert(0, str(ROOT / "Scripts/Proposals"))

import build_ranch_mc_cast_art as gfx_ranch  # noqa: E402
import build_wayward_npcs_art as gfx_w1  # noqa: E402
import stage_ranch_npcs as stager  # noqa: E402
from Tests import test_wayward_travelers as wt  # noqa: E402


SUB_MILK_CART = 0x00
SUB_MALON_MARKET = 0x01
SUB_TALON = 0x10
SUB_RANCH_HAND = 0x12

MASK_DEKU = 0x01
MASK_WOLF = 0x03
MASK_BUNNY = 0x04
MASK_HORSE = 0x09


def make_combined_ranch_harness_asm() -> str:
    """Assemble real wayward_villager.asm + ranch_girl.asm + ranch_milk.asm + richard_quest.asm."""
    return r"""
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
; wayward_villager.asm ChurchCast_Draw deps (Core/ram.asm, shrine_caretaker.asm), as in test_goron_villager_cast
INDOORS     = $1B
ROOM        = $A0
ROOMH       = $A1
ChurchCast_Gfx = $008000

LinkSomaria = $02E4
POSZ = $24
POSZH = $25
Sprite_CheckActive = $30FE00
SpriteDraw_RaceGameLady = $30FE04
Link_ReceiveItem = $0791B3
HouseVillager_Main = $30FE08
Sprite_SetupHitBox = $30FE0C
Sprite_SetupHitBox_Alt = $30FE10
Link_SetupHitBox = $30FE14
DragPlayer = $30FE18
HandleIndoorCameraAndDoors = $30FE1C
Link_CancelDash = $30FE20
Sprite_Move = $30FE24
Sprite_InvertSpeed_XY = $30FE28
Sprite_BounceFromTileCollision = $30FE2C
Sprite_MoveHoriz = $30FE30

; Bank $1A stub for ChickenLady's local JSR Sprite_CheckIfActive_Bank1A ($1AF954)
org $1AF954
  RTS

; Vanilla $05:E69A ($3D OldSnitch main): Subtype==0 -> RaceGameLady; Subtype!=0 -> JSL ChickenLady ($1AFECF)
org $05E69A
  LDA.w SprSubtype, X : BEQ .snitch_sub0
    JSL ChickenLady
    RTL
.snitch_sub0
  JSL SpriteDraw_RaceGameLady
  RTL

org $05E675
  RTL

org $308000
incsrc "Core/sprite_new_table.asm"
incsrc "Sprites/NPCs/wayward_villager.asm"

org $328000
incsrc "Sprites/NPCs/ranch_girl.asm"
incsrc "Sprites/NPCs/ranch_milk.asm"

org $348000
incsrc "Overworld/richard_quest.asm"
"""


def build_combined_rom() -> tuple[bytes, dict[str, int]]:
    asar = shutil.which("asar")
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-ranch-npcs-test-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(make_combined_ranch_harness_asm(), encoding="utf-8")
        buf = bytearray(0x400000)
        buf[wt.lorom_pc(0x0DB080 + 0x3C)] = 0x82
        buf[wt.lorom_pc(0x0DB080 + 0x3D)] = 0x82
        rom.write_bytes(buf)
        res = subprocess.run(
            [asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
             f"--symbols-path={sym}", str(src), str(rom)],
            cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), wt.parse_sym(sym)


class RanchNpcsAndPowderMalonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = build_combined_rom()
        cls.lib = wt.lakesnes_lib()
        if cls.lib is None:
            raise unittest.SkipTest("lakesnes CPU library not found")

    def new_harness(self) -> wt.Harness:
        h = wt.Harness(self.lib, self.rom, self.labels)
        h.add_stub("Sprite_DirectionToFacePlayer", lambda hh: setattr(hh.cpu, "y", 2))
        h.add_stub("Sprite_Move", lambda _hh: None)
        h.add_stub("Sprite_MoveHoriz", lambda _hh: None)
        return h

    def _stream_pack_8_frames(self, h: wt.Harness, *, module: int = 0x09) -> None:
        h.put(0x10, module)
        h.put16(0x0ADC, 0x1234)
        for _ in range(8):
            h.call_jsl(self.labels["WaywardNpc_NmiUpload"], mf=True, xf=False, dbr=0x00)
        self.assertEqual(h.get(wt.WW_VRAM_STATE), 0x01)

    def test_01_pack3_art_rom_embed_and_8stage_nmi_streaming(self) -> None:
        # Both art generators --check cleanly
        for script in ("build_wayward_npcs_art.py", "build_ranch_mc_cast_art.py"):
            res = subprocess.run(
                [sys.executable, str(ROOT / "Scripts/Generate" / script), "--check"],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

        # Pack 3 embedded bit-exact in Bank $6B and within slice bounds
        s3, e3 = self.labels["RanchMcCast_GfxStart"], self.labels["RanchMcCast_GfxEnd"]
        self.assertEqual(s3 >> 16, 0x6B)
        self.assertEqual(e3 - s3, 2048)
        self.assertLessEqual(self.labels["WaywardVillager_CodeEnd"], 0x34E000)
        self.assertLessEqual(self.labels["WaywardMcCast_Bank6BEnd"], 0x6C0000)

        exp3 = (ROOT / "Data/graphics/npcs/ranch_mc_cast.4bpp").read_bytes()
        self.assertEqual(self.rom[wt.lorom_pc(s3):wt.lorom_pc(e3)], exp3)

        # Stream Pack 3 via WaywardNpc_EnsurePack(3) + 8 frames WaywardNpc_NmiUpload -> VRAM $5400-$57FF
        h = self.new_harness()
        h.put(0x10, 0x07)  # Indoors Room $101!
        h.put(0x1B, 0x01)
        h.put16(0xA0, 0x0101)
        h.call_jsl(self.labels["WaywardNpc_EnsurePack"], a=0x03, dbr=0x05)
        self.assertEqual(h.get(wt.WW_VRAM_PACK), 0x03)
        self.assertEqual(h.get(wt.WW_VRAM_STATE), 0x80)
        self._stream_pack_8_frames(h, module=0x07)
        self.assertEqual(
            bytes(h.vram[0x5400 * 2 : 0x5800 * 2]),
            gfx_ranch.OUT_YAZE_4BPP.read_bytes(),
        )

    def test_02_bug_a_room108_powdered_cucco_streams_and_renders_indoors(self) -> None:
        """Bug A regression: WaywardTravel_Tick MUST NOT cancel Slot-1 NMI streaming in Room $108!"""
        h = self.new_harness()
        slot = 0
        h.put(0x10, 0x07)  # Underworld / Indoors
        h.put(0x11, 0x00)
        h.put(0x1B, 0x01)
        h.put16(0xA0, 0x0108)  # Room $108 Chicken House
        h.put16(wt.CAM_X, 0x1000)
        h.put16(wt.CAM_Y, 0x2080)
        h.set_spr_pos(0x1090, 0x2150, slot)
        h.put16(wt.LINK_X, 0x1070)
        h.put16(wt.LINK_Y, 0x2190)  # Below Malon (> 48px Y) -> Front pose
        h.put(wt.SPR_STATE + slot, 0x09)
        h.put(wt.SPR_TYPE + slot, 0x3D)
        h.put(wt.SPR_SUBTYPE + slot, 0x01)  # Powdered Cucco!
        h.put(wt.SPR_TIMERA + slot, 0x20)
        h.put16(0x0ADC, 0x1234)

        # Simulate 8 full game frames: ChickenLady -> WaywardTravel_Tick -> NMI upload!
        for frame in range(8):
            h.call_jsl(self.labels["RichardLady_Main"], x=slot, dbr=0x05)
            h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            self.assertNotEqual(
                h.get(wt.WW_VRAM_STATE), 0x00,
                f"Frame {frame}: WaywardTravel_Tick wiped indoor WaywardNpc_VramState in Room $108!",
            )
            h.call_jsl(self.labels["WaywardNpc_NmiUpload"], mf=True, xf=False, dbr=0x00)

        self.assertEqual(h.get(wt.WW_VRAM_STATE), 0x01)
        # Room $108 hosts Dairy Hand ($12, Pack 3) alongside Powdered Malon -> Pack 3 streams cleanly!
        self.assertEqual(h.get(wt.WW_VRAM_PACK), 0x03)
        self.assertEqual(
            bytes(h.vram[0x5400 * 2 : 0x5800 * 2]),
            gfx_ranch.OUT_YAZE_4BPP.read_bytes(),
        )

        # Frame 9 renders crisp 5-slot Literal MC Malon OAM with zero Pack 3 thrash!
        h.put(wt.SPR_GFX + slot, 0x00)
        h.call_jsl(self.labels["RichardLady_Main"], x=slot, dbr=0x05)
        oam = h.read_oam(5)
        self.assertEqual(
            [(c, p, hi) for _, _, c, p, hi in oam],
            [(0x48, 0x29, 0x02), (0x6C, 0x29, 0x00), (0x6D, 0x29, 0x00), (0x6C, 0x28, 0x00), (0x6D, 0x28, 0x00)],
        )
        self.assertNotIn("SpriteDraw_RaceGameLady", h.calls)

        # Also verify Room $101 Back Room (Malon's Bedroom, Y=$2080) streams Pack 0 cleanly with no indoor $30!
        hb = self.new_harness()
        hb.put(0x10, 0x07)
        hb.put(0x11, 0x00)
        hb.put(0x1B, 0x01)
        hb.put16(0xA0, 0x0101)
        hb.put16(wt.CAM_X, 0x0300)
        hb.put16(wt.CAM_Y, 0x2000)
        hb.set_spr_pos(0x0370, 0x2060, 0)
        hb.put16(wt.LINK_X, 0x0370)
        hb.put16(wt.LINK_Y, 0x20A0)
        hb.put(wt.SPR_STATE + 0, 0x09)
        hb.put(wt.SPR_TYPE + 0, 0x3D)
        hb.put(wt.SPR_SUBTYPE + 0, 0x01)
        hb.put(wt.SPR_TIMERA + 0, 0x20)
        hb.put16(0x0ADC, 0x1234)
        for _ in range(8):
            hb.call_jsl(self.labels["RichardLady_Main"], x=0, dbr=0x05)
            hb.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            hb.call_jsl(self.labels["WaywardNpc_NmiUpload"], mf=True, xf=False, dbr=0x00)
        self.assertEqual(hb.get(wt.WW_VRAM_STATE), 0x01)
        self.assertEqual(hb.get(wt.WW_VRAM_PACK), 0x00)
        self.assertEqual(bytes(hb.vram[0x5400 * 2 : 0x5800 * 2]), gfx_w1.OUT_YAZE_4BPP.read_bytes())

    def test_03_bug_b_ow00_midday_talon_ranchhand_and_powdered_malon_zero_thrash(self) -> None:
        """Bug B regression: OW $00 midday Talon+RanchHand (Pack 3) + Powdered Malon ($3D Sub $01) never thrash!"""
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x00)
        h.put(wt.TIME_HOURS, 13)
        h.put(wt.SIDEQUEST2, 0x01)
        h.put16(wt.CAM_X, 0x01C0)
        h.put16(wt.CAM_Y, 0x0180)
        h.put16(wt.LINK_X, 0x0230)
        h.put16(wt.LINK_Y, 0x0240)

        # WaywardTravel_Tick spawns Talon ($10) + Ranch Dairy Hand ($12) using Pack 3
        h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(h.get(wt.WW_VRAM_PACK), 0x03)
        self._stream_pack_8_frames(h, module=0x09)

        # Find spawned Talon & RanchHand slots
        talon_sl = next(s for s in range(16) if h.get(wt.SPR_STATE + s) and h.get(wt.SPR_SUBTYPE + s) == SUB_TALON)
        hand_sl = next(s for s in range(16) if h.get(wt.SPR_STATE + s) and h.get(wt.SPR_SUBTYPE + s) == SUB_RANCH_HAND)

        # Spawn Powdered-Cucco Malon ($3D Sub $01) right beside them!
        malon_sl = 2
        h.put(wt.SPR_STATE + malon_sl, 0x09)
        h.put(wt.SPR_TYPE + malon_sl, 0x3D)
        h.put(wt.SPR_SUBTYPE + malon_sl, 0x01)
        h.set_spr_pos(0x0268, 0x01E8, malon_sl)
        h.put(wt.SPR_TIMERA + malon_sl, 0x20)

        # Run ALL THREE in the same frame loop for 5 frames -> Pack MUST stay 3, State MUST stay 1!
        for _ in range(5):
            h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=talon_sl, dbr=0x00)
            self.assertEqual([c for _, _, c, _, _ in h.read_oam(8)], [0x40, 0x60, 0x42, 0x52, 0x62, 0x72, 0x6C, 0x6D])

            h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=hand_sl, dbr=0x00)
            self.assertEqual([c for _, _, c, _, _ in h.read_oam(5)], [0x46, 0x68, 0x69, 0x6C, 0x6D])

            h.call_jsl(self.labels["RichardLady_Main"], x=malon_sl, dbr=0x05)
            self.assertEqual([c for _, _, c, _, _ in h.read_oam(5)], [0x48, 0x6C, 0x6D, 0x6C, 0x6D])

            self.assertEqual(h.get(wt.WW_VRAM_PACK), 0x03, "Pack thrashed away from Pack 3!")
            self.assertEqual(h.get(wt.WW_VRAM_STATE), 0x01, "VramState dropped out of ready ($01)!")

    def test_04_negative_control_3d_sub0_richard_lady_and_3c_untouched(self) -> None:
        """Negative control: $3D Subtype=$00 (Wayward Richard Lady) stays 100% vanilla RaceGameLady."""
        self.assertEqual(self.rom[wt.lorom_pc(0x0DB080 + 0x3D)], 0x85)
        self.assertEqual(self.rom[wt.lorom_pc(0x0DB080 + 0x3C)], 0x82)

        h = self.new_harness()
        slot = 4
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)  # Wayward Village
        h.put(wt.SPR_STATE + slot, 0x09)
        h.put(wt.SPR_TYPE + slot, 0x3D)
        h.put(wt.SPR_SUBTYPE + slot, 0x00)  # Richard Lady (Sub $00!)
        h.call_jsl(self.labels["RichardLady_Main"], x=slot, dbr=0x05)
        self.assertIn("SpriteDraw_RaceGameLady", h.calls)
        self.assertEqual(h.get(wt.WW_VRAM_STATE), 0x00, "$3D Sub $00 must NEVER claim Wayward Slot 1!")

        # Also test Richard Lady indoors in Room $0106
        h2 = self.new_harness()
        h2.put(0x10, 0x07)
        h2.put(0x1B, 0x01)
        h2.put16(0xA0, 0x0106)
        h2.put(wt.SPR_STATE + slot, 0x09)
        h2.put(wt.SPR_TYPE + slot, 0x3D)
        h2.put(wt.SPR_SUBTYPE + slot, 0x00)
        h2.call_jsl(self.labels["RichardLady_Main"], x=slot, dbr=0x05)
        self.assertIn("SpriteDraw_RaceGameLady", h2.calls)
        self.assertEqual(h2.get(wt.WW_VRAM_STATE), 0x00)

    def test_05_powdered_malon_directional_facing_post_reveal_talk_and_masks(self) -> None:
        h = self.new_harness()
        slot = 1
        h.put(0x10, 0x07)
        h.put(0x1B, 0x01)
        h.put16(0xA0, 0x0108)
        h.put16(wt.CAM_X, 0x1000)
        h.put16(wt.CAM_Y, 0x2080)
        h.set_spr_pos(0x1080, 0x2120, slot)
        h.put(wt.SPR_STATE + slot, 0x09)
        h.put(wt.SPR_TYPE + slot, 0x3D)
        h.put(wt.SPR_SUBTYPE + slot, 0x01)
        h.put(wt.WW_VRAM_STATE, 0x01)
        h.put(wt.WW_VRAM_PACK, 0x00)
        h.put(wt.WW_LAST_AREA, 0x08)
        h.put(wt.WW_LAST_IND, 0x81)
        h.put(0x1A, 0x00)

        # Link to Left within 48 px -> Side Left ($29, CHR $4C/$6E/$6F)
        h.put16(wt.LINK_X, 0x1060)
        h.put16(wt.LINK_Y, 0x2120)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        self.assertEqual([(c, p) for _, _, c, p, _ in h.read_oam(3)], [(0x4C, 0x29), (0x6E, 0x29), (0x6F, 0x29)])

        # Link to Right within 48 px -> Side Right H-flip ($69, CHR $4C/$6E/$6F, bottom X swapped!)
        h.put16(wt.LINK_X, 0x10A0)
        h.put16(wt.LINK_Y, 0x2120)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        oam_r = h.read_oam(3)
        self.assertEqual([(c, p) for _, _, c, p, _ in oam_r], [(0x4C, 0x69), (0x6E, 0x69), (0x6F, 0x69)])
        self.assertEqual((oam_r[1][0], oam_r[2][0]), (0x88, 0x80))

        # Post-reveal solicited talk with Bunny Hood ($04) + Post-D5 milk offer ($0187)
        h.put(wt.FLUTE_FLAG, 0x01)
        h.put(wt.CRYSTALS, 0x04)  # D5 cleared
        h.put(wt.CURRENT_MASK, MASK_BUNNY)
        h.put(wt.QUEST_FLAGS, wt.WQ_POST_START)
        h.talk_accept = True
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        self.assertEqual(h.msg_log[-1], 0x0187)
        self.assertEqual(h.get(0x012F), 0x20, "Bunny Hood must trigger upbeat reaction chime!")
        self.assertTrue(h.get(wt.QUEST_FLAGS) & wt.WQ_POST_DELIV, "Post-reveal talk completes Postman delivery!")
        self.assertEqual(h.get(wt.SPR_MISCD + slot), 0x02)

        # Wolf Mask ($03) pre-D5 curse reminder ($010E) + startled cluck chime ($30)
        h.put(0x10, 0x07)
        h.put(wt.SPR_MISCD + slot, 0x00)
        h.put(wt.CRYSTALS, 0x00)
        h.put(wt.CURRENT_MASK, MASK_WOLF)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        self.assertEqual(h.msg_log[-1], 0x010E)
        self.assertEqual(h.get(0x012E), 0x30)

    def test_06_room101_and_room108_ranch_lifecycle_cure_shift_gating_and_dedup(self) -> None:
        # 1. Uncured in Room $101 Right Wing ($3F Farmhouse South Quad): Talon spawns, Malon MUST NOT spoil curse!
        h = self.new_harness()
        h.put(0x10, 0x07)
        h.put(0x1B, 0x01)
        h.put16(0xA0, 0x0101)
        h.put16(wt.LINK_X, 0x0378)  # Right wing ($3F)
        h.put16(wt.LINK_Y, 0x21B0)  # South Farmhouse quad
        h.put(wt.SIDEQUEST2, 0x00)  # Uncured!
        h.put(wt.TIME_HOURS, 13)
        h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        subs = sorted(h.get(wt.SPR_SUBTYPE + s) for s in range(16) if h.get(wt.SPR_STATE + s) and h.get(wt.SPR_TYPE + s) == 0x30)
        self.assertEqual(subs, [SUB_TALON])
        self.assertEqual(h.get(wt.WW_VRAM_PACK), 0x03)

        # Prep filter also despawns ROM-placed indoor Malon when uncured!
        h.put(wt.SPR_STATE + 3, 0x09)
        h.put(wt.SPR_TYPE + 3, 0x30)
        h.put(wt.SPR_SUBTYPE + 3, SUB_MALON_MARKET)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Prep"], x=3, dbr=0x00)
        self.assertEqual(h.get(wt.SPR_STATE + 3), 0x00, "Uncured Malon must despawn in Room $101!")

        # Uncured Back Room (Y < $2100, Malon's Bedroom with cursed pot Cucco) & Milk Shed ($3E, X < $0300): uncluttered!
        for lx, ly, tag in ((0x0378, 0x2080, "Back Room"), (0x0278, 0x21B0, "Milk Shed")):
            hb = self.new_harness()
            hb.put(0x10, 0x07)
            hb.put(0x1B, 0x01)
            hb.put16(0xA0, 0x0101)
            hb.put16(wt.LINK_X, lx)
            hb.put16(wt.LINK_Y, ly)
            hb.put(wt.SIDEQUEST2, 0x01)
            hb.put(wt.TIME_HOURS, 21)
            hb.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            sb = [s for s in range(16) if hb.get(wt.SPR_STATE + s) and hb.get(wt.SPR_TYPE + s) == 0x30]
            self.assertEqual(sb, [], f"Room $101 {tag} must stay uncluttered!")

        # 2a. Cured Morning (08:00): Malon is OUTSIDE on OW $00 beside Milk Cart (NOT inside Room $101)!
        hm = self.new_harness()
        hm.put(0x10, 0x07)
        hm.put(0x1B, 0x01)
        hm.put16(0xA0, 0x0101)
        hm.put16(wt.LINK_X, 0x0378)
        hm.put16(wt.LINK_Y, 0x21B0)
        hm.put(wt.SIDEQUEST2, 0x01)
        hm.put(wt.TIME_HOURS, 8)
        hm.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        subs_m = sorted(hm.get(wt.SPR_SUBTYPE + s) for s in range(16) if hm.get(wt.SPR_STATE + s) and hm.get(wt.SPR_TYPE + s) == 0x30)
        self.assertEqual(subs_m, [SUB_TALON], "Morning cured Malon must be outside on OW $00, not indoors!")

        # 2b. Cured Night (21:00) in Right Wing ($3F): BOTH Malon + Talon home together (zero duplicates!)
        h2 = self.new_harness()
        h2.put(0x10, 0x07)
        h2.put(0x1B, 0x01)
        h2.put16(0xA0, 0x0101)
        h2.put16(wt.LINK_X, 0x0378)
        h2.put16(wt.LINK_Y, 0x21B0)
        h2.put(wt.SIDEQUEST2, 0x01)
        h2.put(wt.TIME_HOURS, 21)
        h2.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        h2.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)  # Dedup check!
        subs2 = sorted(h2.get(wt.SPR_SUBTYPE + s) for s in range(16) if h2.get(wt.SPR_STATE + s) and h2.get(wt.SPR_TYPE + s) == 0x30)
        self.assertEqual(subs2, [SUB_MALON_MARKET, SUB_TALON])

        # 2c. Never spawn duplicate $30.$01 Malon in Room $101 if $3D.$01 or pot-spawned $3D.$02 Powdered Malon is live!
        for pow_sub in (0x01, 0x02):
            h2b = self.new_harness()
            h2b.put(0x10, 0x07)
            h2b.put(0x1B, 0x01)
            h2b.put16(0xA0, 0x0101)
            h2b.put16(wt.LINK_X, 0x0378)
            h2b.put16(wt.LINK_Y, 0x21B0)
            h2b.put(wt.SIDEQUEST2, 0x01)
            h2b.put(wt.TIME_HOURS, 21)
            h2b.put(wt.SPR_STATE + 1, 0x09)
            h2b.put(wt.SPR_TYPE + 1, 0x3D)
            h2b.put(wt.SPR_SUBTYPE + 1, pow_sub)
            h2b.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            subs2b = sorted(h2b.get(wt.SPR_SUBTYPE + s) for s in range(16) if h2b.get(wt.SPR_STATE + s) and h2b.get(wt.SPR_TYPE + s) == 0x30)
            self.assertEqual(subs2b, [SUB_TALON], f"Must not duplicate Malon while $3D.${pow_sub:02X} is live!")

        # 3. Spacious Room $108 Chicken House: Dairy Hand ($12) at (5,24) = ($1050,$2180), Day/Night talk & Deku chime!
        h3 = self.new_harness()
        h3.put(0x10, 0x07)
        h3.put(0x1B, 0x01)
        h3.put16(0xA0, 0x0108)
        h3.put16(wt.CAM_X, 0x1000)
        h3.put16(wt.CAM_Y, 0x2110)
        h3.put16(wt.LINK_X, 0x1050)
        h3.put16(wt.LINK_Y, 0x21C0)
        h3.put(wt.SIDEQUEST2, 0x01)
        h3.put(wt.TIME_HOURS, 21)  # Night
        h3.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self._stream_pack_8_frames(h3, module=0x07)
        hand_sl = next(s for s in range(16) if h3.get(wt.SPR_STATE + s) and h3.get(wt.SPR_SUBTYPE + s) == SUB_RANCH_HAND)
        hx = h3.get(wt.SPR_X + hand_sl) | (h3.get(wt.SPR_XH + hand_sl) << 8)
        hy = h3.get(wt.SPR_Y + hand_sl) | (h3.get(wt.SPR_YH + hand_sl) << 8)
        self.assertEqual((hx, hy), (0x1050, 0x2180))
        h3.put(wt.CURRENT_MASK, MASK_DEKU)
        h3.talk_accept = True
        # Uncured Ranch Girl -> Dairy Hand falls through to default ranch hint ($025B) + Deku chime
        h3.put(wt.SIDEQUEST2, 0x00)
        h3.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=hand_sl, dbr=0x00)
        self.assertEqual([c for _, _, c, _, _ in h3.read_oam(5)], [0x46, 0x68, 0x69, 0x6C, 0x6D])
        self.assertEqual(h3.msg_log[-1], 0x025B)  # Ranch hint (day & night, 90a7e8932)
        self.assertEqual(h3.get(0x012E), 0x2A, "Deku Mask must trigger wooden chirp reaction!")

        # Daytime talk (uncured) -> still $025B + animated walk frame 1 ($46/$78/$79)
        h3.put(0x10, 0x07)
        h3.put(wt.TIME_HOURS, 8)
        h3.put(0x1A, 0x20)
        h3.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=hand_sl, dbr=0x00)
        h3.put(0x10, 0x07)
        h3.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=hand_sl, dbr=0x00)
        self.assertEqual([c for _, _, c, _, _ in h3.read_oam(5)], [0x46, 0x78, 0x79, 0x6C, 0x6D])
        self.assertEqual(h3.msg_log[-1], 0x025B)

        # Cured Ranch Girl -> Cucco Roundup provisional messages $025D..$0260
        h3.put(wt.SIDEQUEST2, 0x01)
        h3.put(0x7EF485, 0x00)  # TotoCuccoRoundupFlags: 0 home -> Ask ($025D)
        h3.put(0x7EF348, 0x00)  # BunnyHood unowned
        h3.put(0x10, 0x07)
        h3.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=hand_sl, dbr=0x00)
        self.assertEqual(h3.msg_log[-1], 0x025D)

        h3.put(0x7EF485, 0x03)  # 2 home -> Progress ($025E)
        h3.put(0x10, 0x07)
        h3.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=hand_sl, dbr=0x00)
        self.assertEqual(h3.msg_log[-1], 0x025E)

        h3.put(0x7EF485, 0x07)  # All 3 home -> Reward ($025F) + latches HandRewardPending
        h3.put(0x10, 0x07)
        h3.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=hand_sl, dbr=0x00)
        self.assertEqual(h3.msg_log[-1], 0x025F)
        self.assertEqual(h3.get(wt.SPR_MISCD + hand_sl), 0x03)

        h3.put(wt.SPR_MISCD + hand_sl, 0x00)
        h3.put(0x7EF348, 0x01)  # BunnyHood owned + all 3 home -> Thanks ($0260)
        h3.put(0x10, 0x07)
        h3.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=hand_sl, dbr=0x00)
        self.assertEqual(h3.msg_log[-1], 0x0260)

        # Midday cured (13:00) in Room $108: Dairy Hand yields indoors (she is outdoors on OW $00!)
        h3.put(wt.TIME_HOURS, 13)
        h3.call_jsl(self.labels["Sprite_WaywardVillager_Prep"], x=hand_sl, dbr=0x00)
        self.assertEqual(h3.get(wt.SPR_STATE + hand_sl), 0x00, "Midday cured Dairy Hand must yield in Room $108!")

    def test_07_bug_c_ow00_ranch_cuccos_protected_from_road_thinning(self) -> None:
        """Bug C regression: Ranch Cuccos ($0B) on OW $00 MUST survive right next to Talon/Milk Cart!"""
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x00)  # Loom / Toto Ranch!
        h.put(wt.TIME_HOURS, 13)
        h.put(wt.SIDEQUEST2, 0x01)
        # Seed a Cucco ($0B) AND a hostile Octorok ($08) right beside Talon ($0220, $01E8)
        h.put(wt.SPR_STATE + 2, 0x09)
        h.put(wt.SPR_TYPE + 2, 0x0B)
        h.set_spr_pos(0x0228, 0x01EC, 2)
        h.put(wt.SPR_STATE + 3, 0x09)
        h.put(wt.SPR_TYPE + 3, 0x08)
        h.set_spr_pos(0x0228, 0x01EC, 3)

        h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(h.get(wt.SPR_STATE + 2), 0x09, "OW $00 Ranch Cucco must NEVER be thinned!")
        self.assertEqual(h.get(wt.SPR_STATE + 3), 0x00, "Hostile enemy beside Talon must still be thinned!")

        # OW $23 (Wayward Village) daytime (13:00, Anju off-duty): Cuccos ($0B) MUST survive right beside live $30 villagers!
        hv = self.new_harness()
        hv.put(0x10, 0x09)
        hv.put(0x8A, 0x23)  # Wayward Village
        hv.put(wt.TIME_HOURS, 13)
        hv.put(wt.SPR_STATE + 1, 0x09)
        hv.put(wt.SPR_TYPE + 1, 0x30)  # Live Wayward villager (not Anju)
        hv.put(wt.SPR_SUBTYPE + 1, 0x01)
        hv.set_spr_pos(0x0D40, 0x0900, 1)
        hv.put(wt.SPR_STATE + 2, 0x09)
        hv.put(wt.SPR_TYPE + 2, 0x0B)  # Wayward Village Cucco right beside villager
        hv.set_spr_pos(0x0D48, 0x0904, 2)
        hv.put(wt.SPR_STATE + 3, 0x09)
        hv.put(wt.SPR_TYPE + 3, 0x08)  # Hostile Octorok right beside villager
        hv.set_spr_pos(0x0D48, 0x0904, 3)

        hv.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(hv.get(wt.SPR_STATE + 2), 0x09, "OW $23 Wayward Village Cucco must NEVER be thinned!")
        self.assertEqual(hv.get(wt.SPR_STATE + 3), 0x00, "Hostile enemy beside Wayward villager must still be thinned!")

    def test_08_stager_guardrails_and_cas_revert_roundtrip(self) -> None:
        # 1. Protected path refusals
        for bad in (
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            ROOT / "Roms/oos168.sfc",
            ROOT / "DevBuilds/test.sfc",
            Path("/Users/scawful/src/hobby/oracle-of-secrets/foo.sfc"),
            ROOT / "staged.sfc",
        ):
            with self.assertRaises(PermissionError, msg=f"Should refuse {bad}"):
                stager.validate_safe_write_target(bad)

        # 2. Exact CAS hunk round-trip & tamper rejection
        with tempfile.TemporaryDirectory(prefix="oos-ranch-cas-") as td_str:
            td = Path(td_str)
            rom_p = td / "disp.sfc"
            mf_p = td / "disp.json"
            before = bytearray(b"\x00" * 64)
            after = bytearray(before)
            after[10:15] = b"\x30\x19\x16\x10\xFF"
            after[40:42] = b"\xAB\xCD"
            hunks = stager.compute_cas_hunks(bytes(before), bytes(after))
            self.assertEqual(len(hunks), 2)
            rom_p.write_bytes(after)
            mf_p.write_text(json.dumps({
                "sha256_before": hashlib.sha256(before).hexdigest(),
                "sha256_after": hashlib.sha256(after).hexdigest(),
                "hunks": hunks,
            }))
            rep = stager.revert_staging(rom_p, mf_p)
            self.assertEqual(rep["status"], "reverted")
            self.assertEqual(rom_p.read_bytes(), bytes(before))
            # Idempotent second revert
            rep2 = stager.revert_staging(rom_p, mf_p)
            self.assertEqual(rep2["status"], "already_reverted")
            # Tampered ROM rejected
            rom_p.write_bytes(b"\x99" * 64)
            with self.assertRaises(ValueError):
                stager.revert_staging(rom_p, mf_p)

    def test_09_richard_lady_ow23_dedup_prevents_duplicates(self) -> None:
        """Duplicate Richard Lady fix: RichardLady_Prep deduplicates a 2nd $3D Sub $00 on OW $23."""
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x8A, 0x23)  # Wayward Village
        h.put(0x7EF3C4, 0x00)  # Not delivered

        # Slot 15 already live (e.g. from RichardQuest_TickHomeLady)
        h.put(wt.SPR_STATE + 15, 0x09)
        h.put(wt.SPR_TYPE + 15, 0x3D)
        h.put(wt.SPR_SUBTYPE + 15, 0x00)
        h.call_jsl(self.labels["RichardLady_Prep"], x=15, dbr=0x00)
        self.assertEqual(h.get(wt.SPR_STATE + 15), 0x09, "First Richard Lady must stay alive!")

        # Slot 11 scrolls in from OW $23 ROM list -> MUST deduplicate!
        h.put(wt.SPR_STATE + 11, 0x08)
        h.put(wt.SPR_TYPE + 11, 0x3D)
        h.put(wt.SPR_SUBTYPE + 11, 0x00)
        h.call_jsl(self.labels["RichardLady_Prep"], x=11, dbr=0x00)
        self.assertEqual(h.get(wt.SPR_STATE + 11), 0x00, "Duplicate 2nd Richard Lady MUST despawn!")
        self.assertEqual(h.get(wt.SPR_STATE + 15), 0x09, "Original Richard Lady must remain alive!")

        # Powdered Cucco ($3D Sub $01) on OW $23 is untouched by subtype-0 dedup!
        h.put(wt.SPR_STATE + 5, 0x09)
        h.put(wt.SPR_TYPE + 5, 0x3D)
        h.put(wt.SPR_SUBTYPE + 5, 0x01)
        h.call_jsl(self.labels["RichardLady_Prep"], x=5, dbr=0x00)
        self.assertEqual(h.get(wt.SPR_STATE + 5), 0x09, "$3D Sub $01 must never be touched by Richard dedup!")

    def test_10_reoutlined_talon_and_dairy_hand_crisp_charcoal(self) -> None:
        """Talon and Dairy Hand in ranch_mc_cast_editable.png must carry crisp charcoal (5) crown outlines."""
        sheet, _ = gfx_ranch.build_ranch_mc_cast_grid(root=ROOT)
        # Talon Front hair crown top row (y=6, x=9..13) & symmetric shoulders (x=3,19 at y=20)
        self.assertTrue(all(sheet[6][x] == 5 for x in range(9, 14)), "Talon Front hair crown needs charcoal outline!")
        self.assertEqual((sheet[20][3], sheet[20][19]), (5, 5), "Talon Front shoulders must be symmetric charcoal!")
        # Talon Side hair crown top row (y=6, x=33..38) & front overalls edge (x=27, y=21..23)
        self.assertTrue(all(sheet[6][x] == 5 for x in range(33, 39)), "Talon Side hair crown needs charcoal outline!")
        self.assertTrue(all(sheet[y][27] == 5 for y in (21, 22, 23)), "Talon Side overalls need charcoal outline!")
        # Dairy Hand Front hair crown top row (y=1, x=53..57) & Side hair crown (y=17, x=53..58)
        self.assertTrue(all(sheet[1][x] == 5 for x in range(53, 58)), "Dairy Hand Front crown needs charcoal outline!")
        self.assertTrue(all(sheet[17][x] == 5 for x in range(53, 59)), "Dairy Hand Side crown needs charcoal outline!")


if __name__ == "__main__":
    unittest.main()
