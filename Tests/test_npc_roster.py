#!/usr/bin/env python3
"""Compiled LakeSnes + Schema Verification for Data-Driven Wayward NPC Roster & Trading."""
from __future__ import annotations

import copy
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

import gen_npc_roster  # noqa: E402
from Scripts.QA.lakesnes_gauntlet import parse_wla_symbols  # noqa: E402
from Tests import test_wayward_travelers as wt  # noqa: E402

TRADING_STEP_ADDR = 0x7EF43D
TRADING_CHR_CACHE = 0x7EC87C
CAM_X = 0x00E2
CAM_Y = 0x00E8


def active_wayward_subtypes(roster: dict) -> set[int]:
    """Derive allowed Wayward ($30) runtime subtypes from active roster entries."""
    return {
        int(n["subtype"])
        for n in roster["npcs"]
        if gen_npc_roster.is_wayward_entry(n)
        and bool(n.get("active"))
        and int(n.get("pack_id", -1)) >= 0
        and int(n.get("subtype", -1)) >= 0
    }


def make_harness_asm() -> str:
    return r"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_ITEMS = 0
!DISABLE_SPRITES = 0
!SPECIAL_OVERWORLD_NATIVE = 0
!WAYWARD_TRADING_HOOKS = 1
!SPRITE_NEW_TABLE_DEFINED = 1
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

org $008781
  db $84,$03,$7A,$84,$00,$C2,$30,$29,$FF,$00,$0A,$A8,$68,$85,$01,$C8,$B7,$00,$85,$00,$E2,$30,$A4,$03,$DC,$00,$00

org $0DB080+$3C : db $82
org $0DB080+$3D : db $82
org $05CCD8 : LDA.b #$0C : JSL $00B160

; Stub external symbols not defined in Core/symbols.asm
Sprite_CheckActive              = $30FE00
SpriteDraw_RaceGameLady         = $30FE04
HouseVillager_Main              = $30FE08
RanchGirl_SellMilk_Long         = $30FE0C
LoadDayNightPaletteEffect       = $30FE10
Link_ReceiveItem                = $30FE14
Sprite_Move                     = $30FE18 ; ranch_cucco_roundup.asm deps
Sprite_InvertSpeed_XY           = $30FE1C
Sprite_BounceFromTileCollision  = $30FE20
Sprite_MoveHoriz                = $30FE24 ; wayward_villager.asm Malon driver road leg

org $30FE00 : RTL
org $30FE04 : RTL
org $30FE08 : RTL
org $30FE0C : RTL
org $30FE10 : RTL
org $30FE14 : RTL
org $30FE18 : RTL
org $30FE1C : RTL
org $30FE20 : RTL
org $30FE24 : RTL

org $2DFE00
Menu_Equipment_CountLow:
  db $8B,$8D,$8F,$91,$93,$95
Menu_Equipment_SupplyNames:
  fillbyte $20 : fill 84
Menu_Quest_Number3_Long:
  RTL
MenuMap_DrawTopFooter_Long:
  RTL

; wayward_villager.asm ChurchCast_Draw deps (Core/ram.asm, shrine_caretaker.asm), as in test_goron_villager_cast
INDOORS     = $1B
ROOM        = $A0
ROOMH       = $A1
ChurchCast_Gfx = $008000

org $308000
incsrc "Core/sprite_new_table.asm"

org $34BC00
incsrc "Sprites/NPCs/wayward_villager.asm"

pushpc
org $2B8000
incsrc "Items/trading_quest.asm"
pullpc

org $05CC80
ChickenLady:
  PHB : PHK : PLB
  if defined("WAYWARD_NPC_DRAW_MALON")
    JSL WaywardNpc_EnsureAndDrawMalon
  endif
  PLB
  RTL

Bank05_VillageElder:
  PHB : PHK : PLB
  if defined("WAYWARD_NPC_DRAW_ELDER")
    JSL WaywardNpc_EnsureAndDrawElder
  endif
  PLB
  RTL

DekuBaba_NmiUpload:
  JML WaywardNpc_NmiUpload
"""


def build_roster_rom() -> tuple[bytes, dict[str, int]]:
    asar = shutil.which("asar") or getattr(wt, "ASAR", None)
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-npc-roster-test-") as td_str:
        td = Path(td_str)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(make_harness_asm(), encoding="utf-8")
        buf = bytearray(0x400000)
        buf[wt.lorom_pc(0x0DB080 + 0x3C)] = 0x82
        buf[wt.lorom_pc(0x0DB080 + 0x3D)] = 0x82
        buf[wt.lorom_pc(0x05CCD8)] = 0xA0
        buf[wt.lorom_pc(0x05CCD9)] = 0x0C
        buf[wt.lorom_pc(0x05CCDA)] = 0x20
        buf[wt.lorom_pc(0x05CCDB)] = 0x60
        buf[wt.lorom_pc(0x05CCDC)] = 0xB1
        rom.write_bytes(buf)
        res = subprocess.run(
            [str(asar), "--no-title-check", f"-I{ROOT}", "--symbols=wla", str(src), str(rom)],
            cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_wla_symbols(sym)


class NpcRosterAndTradingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = build_roster_rom()
        cls.lib = wt.lakesnes_lib()
        if cls.lib is None:
            raise unittest.SkipTest("lakesnes CPU library not found")

    def new_harness(self) -> wt.Harness:
        return wt.Harness(self.lib, self.rom, self.labels)

    def test_01_roster_schema_manifest_and_generator_check(self) -> None:
        roster = json.loads((ROOT / "Data/npcs/npc_roster.json").read_text(encoding="utf-8"))
        manifest = json.loads((ROOT / "Data/graphics/yaze_editable_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(roster["format"], "oracle_npc_roster_v1")
        self.assertEqual(roster["schema_version"], 1)
        self.assertEqual(roster["default_palette"], "lw_sp4_universal")
        self.assertEqual(gen_npc_roster.validate_roster(roster, manifest, root=ROOT), [])

        by_id = {n["npc_id"]: n for n in roster["npcs"]}
        # Exact active Wayward + Ranch roster (Pack 1 activated in 214f8aa9f; malon_driver added in a2a592612):
        for req_active in (
            "milk_cart", "malon_market", "pack_peddler", "postman", "carpenter",
            "anju", "sweet_granny", "wise_elder", "talon", "mc_elder", "ranch_hand", "malon_driver",
        ):
            self.assertTrue(by_id[req_active]["active"], f"{req_active} must be active")
            self.assertEqual(
                by_id[req_active]["status"], "shipped",
                f"{req_active} is active and must have status='shipped'",
            )
        for req_paused in ("mc_woman", "mc_ingo", "mc_carpenters"):
            self.assertFalse(by_id[req_paused]["active"], f"{req_paused} must be inactive")
        for idx in range(1, 19):
            matches = [n for n in roster["npcs"] if n["npc_id"].startswith(f"mc_donor_{idx:02d}_")]
            self.assertEqual(len(matches), 1, f"Missing catalog donor #{idx}")
            self.assertFalse(matches[0]["active"])
            self.assertEqual(matches[0]["subtype"], -1)
            self.assertEqual(matches[0]["pack_id"], -1)

        self.assertEqual(by_id["talon"]["trade_step"], 1)
        self.assertEqual(by_id["mc_elder"]["trade_step"], 2)

        # CLI checks for both gen_npc_roster.py and sync_yaze_editable_art.py
        for cmd in (
            [sys.executable, str(ROOT / "Scripts/Generate/gen_npc_roster.py"), "--check"],
            [sys.executable, str(ROOT / "Scripts/Generate/sync_yaze_editable_art.py"), "--check"],
        ):
            r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        # Validator rejects multi-pack overlap on OW $23
        bad = copy.deepcopy(roster)
        bad_anju = next(n for n in bad["npcs"] if n["npc_id"] == "anju")
        bad_anju["schedule"][0]["start_hour"] = 12
        bad_anju["schedule"][0]["end_hour"] = 15
        errs = gen_npc_roster.validate_roster(bad, manifest, root=ROOT)
        self.assertTrue(any("Multi-pack Slot-1 conflict" in e for e in errs), errs)

    def test_02_bank6b_pack2_nmi_streaming_bit_exact_and_headroom(self) -> None:
        s_mc = self.labels["WaywardMcCast_GfxStart"]
        e_mc = self.labels["WaywardMcCast_GfxEnd"]
        self.assertEqual(s_mc >> 16, 0x6B)
        self.assertGreaterEqual(s_mc, 0x6BC000)
        self.assertEqual(e_mc - s_mc, 2048)
        self.assertLessEqual(self.labels["WaywardVillager_CodeEnd"], 0x34E000)
        self.assertLessEqual(self.labels["WaywardMcCast_Bank6BEnd"], 0x6C0000)

        exp = (ROOT / "Data/graphics/npcs/wayward_mc_cast.4bpp").read_bytes()
        self.assertEqual(self.rom[wt.lorom_pc(s_mc):wt.lorom_pc(e_mc)], exp)

        # Stream Pack 2 via WaywardNpc_EnsurePack(2) + 8 frames WaywardNpc_NmiUpload -> VRAM $5400-$57FF
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(0x0ADC, 0x1234)
        h.call_jsl(self.labels["WaywardNpc_EnsurePack"], a=0x02, dbr=0x05)
        self.assertEqual(h.get(wt.WW_VRAM_PACK), 0x02)
        self.assertEqual(h.get(wt.WW_VRAM_STATE), 0x80)
        for _ in range(8):
            h.call_jsl(self.labels["WaywardNpc_NmiUpload"], mf=True, xf=False, dbr=0x00)
        self.assertEqual(h.get(wt.WW_VRAM_STATE), 0x01)

        # Verify bit-exact 16x16 blocks in VRAM ($5400-$57FF) vs wayward_mc_cast.4bpp!
        # Stage s writes 4 tiles/block: row0=$5400+col*32, row1=$5500+col*32 (top 8 blocks),
        # row2=$5600+col*32, row3=$5700+col*32 (bot 8 blocks).
        reconstructed = bytearray()
        for blk_y in (0x5400, 0x5600):
            for blk_x in range(8):
                top_b = blk_y * 2 + blk_x * 64
                bot_b = (blk_y + 0x0100) * 2 + blk_x * 64
                reconstructed.extend(h.vram[top_b:top_b + 64])
                reconstructed.extend(h.vram[bot_b:bot_b + 64])
        self.assertEqual(bytes(reconstructed), exp)

    def test_03_talon_oam_front_side_hflip_edge_clip_and_shadows(self) -> None:
        h = self.new_harness()
        slot = 4
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(CAM_X, 0x0680)
        h.put16(CAM_Y, 0x08C0)
        h.set_spr_pos(0x06F8, 0x0930, slot)  # SX=$78 (120), SY=$70 (112)
        h.put(wt.SPR_STATE + slot, 0x09)
        h.put(wt.SPR_TYPE + slot, wt.SPR_ID_WAYWARD)
        h.put(wt.SPR_SUBTYPE + slot, 0x10)  # !Sub_Wayward_Talon
        h.call_jsl(self.labels["Sprite_WaywardVillager_Prep"], x=slot, dbr=0x00)
        h.put(wt.WW_VRAM_STATE, 0x01)
        h.put(wt.WW_VRAM_PACK, 0x02)
        h.put(wt.WW_LAST_AREA, 0x23)

        # 1. Link far away -> Front pose (16x16 $40/$60 @ SX-4, 4x8x8 $42/$52/$62/$72 @ SX+12, 2x8x8 $6C/$6D shadow)
        h.put16(wt.LINK_X, 0x0600)
        h.put16(wt.LINK_Y, 0x0880)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam_f = h.read_oam(8)
        self.assertEqual([c for _, _, c, _, _ in oam_f], [0x40, 0x60, 0x42, 0x52, 0x62, 0x72, 0x6C, 0x6D])
        self.assertEqual([p for _, _, _, p, _ in oam_f], [0x29] * 6 + [0x28] * 2)
        self.assertEqual([hi for _, _, _, _, hi in oam_f], [0x02, 0x02, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00])
        self.assertEqual((oam_f[0][0], oam_f[2][0], oam_f[6][0], oam_f[7][0]), (116, 132, 120, 128))

        # 2. Link within 56px on Left -> tick updates facing, next frame draws Side Left ($44/$64 @ SX+4, strip @ SX-4)
        h.put16(wt.LINK_X, 0x06F8 - 28)
        h.put16(wt.LINK_Y, 0x0930)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam_sl = h.read_oam(8)
        self.assertEqual([c for _, _, c, _, _ in oam_sl], [0x44, 0x64, 0x43, 0x53, 0x63, 0x73, 0x6C, 0x6D])
        self.assertEqual([p for _, _, _, p, _ in oam_sl], [0x29] * 6 + [0x28] * 2)
        self.assertEqual((oam_sl[0][0], oam_sl[2][0]), (124, 116))

        # 3. Link within 56px on Right -> tick updates facing, next frame draws Side Right H-flip ($44/$64 @ SX-4, strip @ SX+12)
        h.put16(wt.LINK_X, 0x06F8 + 28)
        h.put16(wt.LINK_Y, 0x0930)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam_sr = h.read_oam(8)
        self.assertEqual([c for _, _, c, _, _ in oam_sr], [0x44, 0x64, 0x43, 0x53, 0x63, 0x73, 0x6C, 0x6D])
        self.assertEqual([p for _, _, _, p, _ in oam_sr], [0x69] * 6 + [0x28] * 2)
        self.assertEqual((oam_sr[0][0], oam_sr[2][0]), (116, 132))

        # 4. Right screen edge (SX = 248): strip at SX+12=260 hides (Y=$F0) without wrapping to X=4!
        h.put16(CAM_X, 0x0600)
        h.set_spr_pos(0x06F8, 0x0930, slot)  # SX = $F8 (248)
        h.put16(wt.LINK_X, 0x06F8 + 24)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam_edge = h.read_oam(8)
        self.assertEqual(oam_edge[0][0], 244)
        self.assertEqual(oam_edge[2][1], 0xF0, "Right-edge 8x8 strip at SX+12=260 must hide cleanly!")
        self.assertEqual(oam_edge[7][1], 0xF0, "Right-edge shadow SX+8=256 must hide cleanly!")

    def test_04_mc_elder_oam_and_trading_quest_end_to_end(self) -> None:
        h = self.new_harness()
        talon, elder = 4, 5
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(CAM_X, 0x0680)
        h.put16(CAM_Y, 0x08C0)
        h.put(wt.WW_VRAM_STATE, 0x01)
        h.put(wt.WW_VRAM_PACK, 0x02)

        for sl, sub, sx in ((talon, 0x10, 0x06F8), (elder, 0x11, 0x0730)):
            h.put(wt.SPR_STATE + sl, 0x09)
            h.put(wt.SPR_TYPE + sl, wt.SPR_ID_WAYWARD)
            h.put(wt.SPR_SUBTYPE + sl, sub)
            h.set_spr_pos(sx, 0x0930, sl)
            h.call_jsl(self.labels["Sprite_WaywardVillager_Prep"], x=sl, dbr=0x00)
        h.put(wt.WW_VRAM_STATE, 0x01)
        h.put(wt.WW_VRAM_PACK, 0x02)
        h.put(wt.WW_LAST_AREA, 0x23)
        self.assertEqual(h.get(wt.SPR_PROPS0 + elder) & 0x1F, 5)

        # Verify MC Elder draws Front F0 ($46/$66/$67 + 2x8x8 shadow) and F1 ($48/$76/$77) + Side ($4A/$6E/$6F)
        h.put16(wt.LINK_X, 0x0600)
        h.put16(wt.LINK_Y, 0x0880)
        h.put(0x1A, 0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=elder, dbr=0x00)
        self.assertEqual([c for _, _, c, _, _ in h.read_oam(5)], [0x46, 0x66, 0x67, 0x6C, 0x6D])
        h.put(0x1A, 0x20)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=elder, dbr=0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=elder, dbr=0x00)
        self.assertEqual([c for _, _, c, _, _ in h.read_oam(5)], [0x48, 0x76, 0x77, 0x6C, 0x6D])
        h.put16(wt.LINK_X, 0x0730 - 20)
        h.put16(wt.LINK_Y, 0x0930)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=elder, dbr=0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=elder, dbr=0x00)
        self.assertEqual([(c, p) for _, _, c, p, _ in h.read_oam(5)], [(0x4A, 0x29), (0x6E, 0x29), (0x6F, 0x29), (0x6C, 0x28), (0x6D, 0x28)])

        # Trading Quest End-to-End: Step 0 -> Pre; Step 1 (Yoshi Doll) @ Talon -> Step 2 (Velvet Cloak) @ Elder -> Step 3
        h.put(TRADING_STEP_ADDR, 0x00)
        h.talk_accept = True
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=talon, dbr=0x00)
        self.assertEqual(h.get(TRADING_STEP_ADDR), 0x00)
        self.assertEqual(h.msg_log[-1], 0x025C)

        # Grant Yoshi Doll (Step 1) and talk to Talon
        h.put(0x10, 0x09)
        h.put(TRADING_STEP_ADDR, 0x01)
        h.put(TRADING_CHR_CACHE, 0x01)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=talon, dbr=0x00)
        self.assertEqual(h.msg_log[-1], 0x00AD)
        self.assertEqual(h.get(wt.SPR_MISCD + talon), 0x02)

        # Close dialogue box -> completes trade 1 -> 2 cleanly!
        h.put(0x10, 0x09)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=talon, dbr=0x00)
        self.assertEqual(h.get(TRADING_STEP_ADDR), 0x02)
        self.assertEqual(h.get(TRADING_CHR_CACHE), 0xFF)
        self.assertEqual(h.get(0x012F), 0x29)
        self.assertEqual(h.msg_log[-1], 0x0188)

        # Post-trade Talon talk -> post message, keeps Step 2
        h.put(0x10, 0x09)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=talon, dbr=0x00)
        self.assertEqual(h.get(TRADING_STEP_ADDR), 0x02)
        self.assertEqual(h.msg_log[-1], 0x025C)

        # Trade Step 2 (Velvet Cloak) with MC Elder -> advances to Step 3 (Pocket Watch)!
        h.put(0x10, 0x09)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=elder, dbr=0x00)
        self.assertEqual(h.msg_log[-1], 0x00AD)
        h.put(0x10, 0x09)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=elder, dbr=0x00)
        self.assertEqual(h.get(TRADING_STEP_ADDR), 0x03)
        self.assertEqual(h.msg_log[-1], 0x0188)

    def test_05_peddler_fast_right_edge_oam_clamp(self) -> None:
        h = self.new_harness()
        pd = 6
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(CAM_X, 0x0600)
        h.put16(CAM_Y, 0x0800)
        h.put(wt.SPR_STATE + pd, 0x09)
        h.put(wt.SPR_TYPE + pd, wt.SPR_ID_WAYWARD)
        h.put(wt.SPR_SUBTYPE + pd, 0x02)  # !Sub_Wayward_PackPeddler
        h.put(wt.WW_VRAM_STATE, 0x01)
        h.put(wt.WW_VRAM_PACK, 0x01)
        h.put(wt.WW_LAST_AREA, 0x23)

        for sx in (231, 232, 240, 248, 255):
            h.set_spr_pos(0x0600 + sx, 0x0860, pd)
            h.put(wt.SPR_MISCA + pd, 0x00)
            h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pd, dbr=0x00)
            oam = h.read_oam(6)
            self.assertEqual(oam[0][0], (sx - 8) & 0xFF)
            for idx, (ox, oy, _c, _p, _hi) in enumerate(oam):
                if oy != 0xF0:
                    self.assertGreaterEqual(
                        ox, 200,
                        f"Peddler slot {idx} wrapped off right edge to X={ox} at SX={sx}",
                    )

    def test_06_inactive_donors_and_legacy_npcs_never_spawn(self) -> None:
        roster = json.loads((ROOT / "Data/npcs/npc_roster.json").read_text(encoding="utf-8"))
        allowed_subtypes = active_wayward_subtypes(roster)
        self.assertTrue(
            allowed_subtypes,
            "Expected at least one active Wayward ($30) subtype in Data/npcs/npc_roster.json",
        )
        for area in (0x00, 0x0A, 0x11, 0x12, 0x1A, 0x23, 0x2A):
            for cured in (0, 1):
                for hr in range(24):
                    h = self.new_harness()
                    h.put(0x10, 0x09)
                    h.put(0x8A, area)
                    h.put(wt.TIME_HOURS, hr)
                    h.put(wt.SIDEQUEST2, cured)
                    h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
                    for slot in range(16):
                        if h.get(wt.SPR_STATE + slot) and h.get(wt.SPR_TYPE + slot) == wt.SPR_ID_WAYWARD:
                            sub = h.get(wt.SPR_SUBTYPE + slot)
                            self.assertIn(
                                sub, allowed_subtypes,
                                f"Inactive/non-active subtype ${sub:02X} spawned on OW ${area:02X} hr={hr} cured={cured}",
                            )


class ActiveWaywardSubtypesTest(unittest.TestCase):
    def test_filters_inactive_unallocated_and_non_wayward_entries(self) -> None:
        synthetic = {
            "npcs": [
                {"npc_id": "ok_active", "sprite_id": "$30", "subtype": 2, "active": True, "pack_id": 1},
                {"npc_id": "inactive_sub", "sprite_id": "$30", "subtype": 5, "active": False, "pack_id": 1},
                {"npc_id": "catalog_donor", "sprite_id": "$30", "subtype": -1, "active": False, "pack_id": -1},
                {"npc_id": "active_no_pack", "sprite_id": "$30", "subtype": 7, "active": True, "pack_id": -1},
                {"npc_id": "non_wayward_pack", "sprite_id": "$16", "subtype": 9, "active": True, "pack_id": 4},
            ]
        }
        self.assertEqual(active_wayward_subtypes(synthetic), {2})

    def test_live_roster_active_wayward_entries_are_shipped(self) -> None:
        roster = json.loads((ROOT / "Data/npcs/npc_roster.json").read_text(encoding="utf-8"))
        subtypes = active_wayward_subtypes(roster)
        self.assertTrue(subtypes)
        for npc in roster["npcs"]:
            if gen_npc_roster.is_wayward_entry(npc) and npc.get("active"):
                self.assertEqual(
                    npc.get("status"), "shipped",
                    f"Active Wayward NPC {npc['npc_id']} has non-shipped status={npc.get('status')!r}",
                )
                self.assertIn(int(npc["subtype"]), subtypes)


if __name__ == "__main__":
    unittest.main()
