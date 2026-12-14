#!/usr/bin/env python3
"""Compiled 65816 tests for D5 Twinrova Eon Abyss ($7EF3CA==$40) Boss Warp,
full room/retry/victory/death/save-quit lifecycle, WallSel/AbyssGbc bindings,
and Dual-Witch Mirror + Orbiting Twin Elemental Prism sprite sequences.

Executes real assembled routines from the isolated build against LakeSNES CPU.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bosses_sfx_polish import (  # noqa: E402
    CpuHarness,
    get_lakesnes_lib,
    lorom_pc,
    parse_sym,
)

ROOT = Path(__file__).resolve().parents[1]
import os  # noqa: E402
ROM_PATH = Path(os.environ.get("D5_BOSS_ROM", ROOT / "Roms/oos168x.sfc"))
SYM_PATH = Path(os.environ.get("D5_BOSS_SYM", ROM_PATH.with_suffix(".sym") if "D5_BOSS_ROM" in os.environ else ROOT / "Roms/oos168x.sym"))


def _load_compiled():
    if not ROM_PATH.is_file() or not SYM_PATH.is_file():
        return None, None, None
    lib = get_lakesnes_lib()
    if not lib:
        return None, None, None
    return lib, ROM_PATH.read_bytes(), parse_sym(SYM_PATH)


def _signed8(v: int) -> int:
    return v - 256 if v & 0x80 else v


class TwinrovaGbcWarpAndSequenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib, cls.rom, cls.syms = _load_compiled()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes or Roms/oos168x.sfc unavailable")

    def _harness(self, db: int = 0x32) -> CpuHarness:
        h = CpuHarness(self.lib, self.rom, self.syms, default_db=db)
        # Clear BossDir_Var + sprite tables cleanly
        for a in range(0x7FF388, 0x7FF3A0):
            h.put(a, 0)
        for t in (0x0DD0, 0x0E20, 0x0E30, 0x0D00, 0x0D10, 0x0D20, 0x0D30,
                  0x0D80, 0x0DC0, 0x0D90, 0x0E90, 0x0E10, 0x0E50, 0x0CD2,
                  0x0CAA, 0x0E60, 0x0F50, 0x0F60, 0x0ED0, 0x0EC0, 0x0EE0):
            for slot in range(16):
                h.put(0x7E0000 + t + slot, 0)
        return h

    def _stub_common_engine(self, h: CpuHarness):
        for name in (
            "Sound_SetSfx2PanLong",
            "Sound_SetSfx3PanLong",
            "Sprite_ShowMessageUnconditional",
            "Sprite_DamageFlash_Long",
            "Sprite_CheckDamageFromPlayer",
            "Sprite_CheckDamageToPlayerSameLayer",
            "Sprite_CheckTileCollision",
            "Sprite_SpawnPoofGarnish",
            "Sprite_SpawnFireball",
            "Sprite_ProjectSpeedTowardsPlayer",
            "Sprite_DirectionToFacePlayer",
            "Sprite_FloatTowardPlayer",
            "Sprite_CheckTileCollision_long",
            "Sprite_IsBelowPlayer",
            "GetRandomInt",
            "ApplyTwinrovaGraphics",
            "BossKit_FireTrail",
            "BossKit_IceTrail",
            "Sprite_SpawnIceKeese",
            "Sprite_CountActiveById",
            "Sprite_KillFriends",
        ):
            if f"Oracle_{name}" in self.syms or name in self.syms:
                h.add_stub(h.addr(name), name)

        # Preserve ApplyTwinrovaGraphics postcondition when stubbed
        gfx_addr = h.addr("ApplyTwinrovaGraphics")
        def _apply_gfx(harness):
            harness.put(h.addr("Twinrova_GfxUploaded"), 0xCE)
        h.add_stub(gfx_addr, "ApplyTwinrovaGraphics", handler=_apply_gfx)

        # Implement minimal realistic Sprite_SpawnDynamically ($1DF65D) + $0DB818
        # so Twinrova_SpawnSubSprite gets real free slots 1..15.
        spawn_addr = h.addr("Sprite_SpawnDynamically")
        def _spawn_dyn(harness):
            kind = harness.cpu.a & 0xFF
            chosen = 0xFF
            for s in range(15, 0, -1):
                if harness.get(0x7E0DD0 + s) == 0:
                    chosen = s
                    break
            if chosen == 0xFF:
                harness.cpu.y = 0xFF
                harness.cpu.n = True
                return
            harness.put(0x7E0E20 + chosen, kind)
            harness.put(0x7E0DD0 + chosen, 9)
            src = harness.cpu.x & 0x0F
            x16 = harness.get(0x7E0D10 + src) | (harness.get(0x7E0D30 + src) << 8)
            y16 = harness.get(0x7E0D00 + src) | (harness.get(0x7E0D20 + src) << 8)
            harness.put16(0x00, x16)
            harness.put16(0x02, y16)
            harness.cpu.y = chosen
            harness.cpu.n = False
        h.add_stub(spawn_addr, "Sprite_SpawnDynamically", handler=_spawn_dyn)

        prep_props = 0x0DB818
        def _prep_props(harness):
            s = harness.cpu.x & 0x0F
            harness.put(0x7E0F60 + s, 0x83)
            harness.put(0x7E0E60 + s, 0x10)
            harness.put(0x7E0CAA + s, 0x40)
            harness.put(0x7E0B6B + s, 0x02)
            harness.put(0x7E0E40 + s, 0x06)
        h.add_stub(prep_props, "SpritePrep_LoadProperties", handler=_prep_props)

    def test_abyss_style_and_wallsel_room_ac(self):
        # 1. AbyssGbc_GetStyle($5A)
        for world, expected_style in ((0x00, 0x82), (0x40, 0x09)):
            h = self._harness(db=0x5A)
            h.put(0x1B, 1)
            h.put16(0xA0, 0x00AC)
            h.put(0x7EF3CA, world)
            h.call_jsr(h.addr("AbyssGbc_GetStyle"), db=0x5A, max_steps=400)
            self.assertEqual(h.cpu.a & 0xFF, expected_style, f"world=${world:02X}")

        # 2. WallSel_Common: profile 2 (glacia) in LW, profile 4 (abyss_gbc_ee_p5) in Abyss
        base_lw = self.syms["Oracle_WallSel_ProfileBase"]
        slot_src = self.syms["Oracle_WallSel_SlotSrc"]
        for world, expected_prof in ((0x00, 2), (0x40, 4)):
            h = self._harness(db=0x44)
            h.put(0x1B, 1)
            h.put16(0xA0, 0x00AC)
            h.put(0x7EF3CA, world)
            h.put16(0x0E, 0x0001)  # obj $001 North wall -> class 2
            # WallSel_Sub1 expects X = obj * 2 and returns WallSel_BufferOffset ($8357)
            h.call_jsl(h.addr("WallSel_Sub1"), a=0x0001, x=0x0002, db=0x01, mf=False, xf=False, max_steps=1500)
            # Compute expected BufferOffset and Buffer[0..1]
            # Wait: WallSel_Data word 0 for class 2 in profile vs WallSel_Buffer ($7E1EA9)
            self.assertEqual(h.cpu.a & 0xFFFF, 0x8357, f"WallSel_BufferOffset mismatch in world=${world:02X}")
            # Read word 0 written to WallSel_Buffer ($7E1EA9)
            got_w0 = h.get16(0x7E1EA9)
            # Compare against profile's class 2 slot word 0
            # Profile base offset = (prof-1)*84 + 2*2
            pbase = h.get16(base_lw + (expected_prof - 1) * 2)
            src_off = h.get16(slot_src + pbase + 2 * 2)
            # WallSel_Data is span-2 offset (top wall spans 8 words -> src_off points at word 7)
            exp_w0 = h.get16(self.syms["Oracle_WallSel_Data"] + src_off - 14)
            self.assertEqual(got_w0, exp_w0, f"WallSel profile {expected_prof} mismatch")

        # 3. WallSel_HeaderGfx gating:
        # LW unbeaten ($7EF159=0, Crystals=0) -> glacia $17 / pal $26
        # Retry ($7EF159=$02, Crystals=0, world=$00) -> promotes world=$40, sets $0AA1=$0D/$0AA2=$0D/$0AB6=$18
        # Defeated ($7EF159=$02, Crystals=$04, world=$00) -> stays world=$00, glacia $17 / pal $26
        hdr_cases = [
            ("LW fresh", 0x00, 0x00, 0x00, 0x00, 0x17, 0x26),
            ("Abyss active", 0x40, 0x00, 0x00, 0x40, 0x0D, 0x18),
            ("Retry pitfall", 0x00, 0x02, 0x00, 0x40, 0x0D, 0x18),
            ("Post-defeat", 0x00, 0x02, 0x04, 0x00, 0x17, 0x26),
        ]
        for label, world_in, flag_hi, crystals, exp_world, exp_aa2, exp_pal in hdr_cases:
            h = self._harness(db=0x01)
            h.put16(0xA0, 0x00AC)
            h.put(0x7EF3CA, world_in)
            h.put(0x7EF159, flag_hi)
            h.put(0x7EF37A, crystals)
            h.put(h.addr("Twinrova_GfxUploaded"), 0xCE)
            h.put(0x7E0AB6, 0x08)  # PalSet 19 BG pal prior to WallSel_HeaderGfx
            # Set [$0D] pointer in WRAM $1F00 with dummy header byte 2 = $0B at Y+1
            h.put(0x7E1F00, 0x00)
            h.put(0x7E1F01, 0x0B)
            h.put(0x0D, 0x00)
            h.put(0x0E, 0x1F)
            h.put(0x0F, 0x7E)
            h.call_jsl(h.addr("WallSel_HeaderGfx"), y=0x0000, db=0x01, mf=True, xf=False, max_steps=1000)
            self.assertEqual(h.get(h.addr("Twinrova_GfxUploaded")), 0x00, label)
            self.assertEqual(h.get(0x7EF3CA), exp_world, label)
            self.assertEqual(h.get(0x7E0AA2), exp_aa2, label)
            self.assertEqual(h.get(0x7E0AB6), exp_pal, label)
            if exp_world == 0x40:
                self.assertEqual(h.get(0x7E0AA1), 0x0D, label)

    def test_maiden_defer_and_abyss_warp(self):
        mover = h_addr = self.syms["Oracle_Follower_BasicMover"]
        no_xfm = self.syms["Oracle_Follower_BasicMover_no_blind_transform"]
        spawn_target = self.syms["Oracle_Blind_SpawnFromMaiden"]
        # Case A: LW $AC near trigger -> defers Blind_SpawnFromMaiden, warps $7EF3CA=$40, $11=$15
        h = self._harness(db=0x09)
        self._stub_common_engine(h)
        h.rom[lorom_pc(no_xfm)] = 0x60  # RTS cleanly at continuation
        h.add_stub(spawn_target, "Blind_SpawnFromMaiden")
        h.put(0x10, 7)
        h.put(0x11, 0)
        h.put16(0xA0, 0x00AC)
        h.put(0x7EF3CA, 0x00)
        h.put(0x7EF3CC, 0x06)
        h.put(0x7EF37A, 0x00)
        h.put(0x7E0403, 0x00)
        h.put(0x02CF, 0)
        h.put(0x1A00, 0x5C); h.put(0x1A14, 0x15)
        h.put(0x1A28, 0x78); h.put(0x1A3C, 0x19)
        h.put(0x1A50, 0)
        h.call_jsr(mover, db=0x09, max_steps=1000)
        self.assertEqual([c for c in h.calls if c[0] == "Blind_SpawnFromMaiden"], [])
        self.assertEqual(h.get(0x7EF3CA), 0x40)
        self.assertEqual(h.get(0x11), 0x15)
        self.assertEqual(h.get16(0xA2), 0x00AC)
        self.assertEqual(h.get(self.syms["Oracle_Twinrova_WarpPending"]), 1)
        self.assertEqual(h.get(0x7EF3CC), 6)

        # Case B: Submodule != 0 during Module07_15 transition -> still defers
        h.put(0x11, 5)
        h.call_jsr(mover, db=0x09, max_steps=1000)
        self.assertEqual([c for c in h.calls if c[0] == "Blind_SpawnFromMaiden"], [])
        self.assertEqual(h.get(self.syms["Oracle_Twinrova_WarpPending"]), 1)

        # Case C: Abyss $AC settled ($10=7, $11=0, $7EF3CA=$40) -> commits Blind_SpawnFromMaiden!
        h.put(0x11, 0)
        h.call_jsr(mover, db=0x09, max_steps=1000)
        self.assertEqual(len([c for c in h.calls if c[0] == "Blind_SpawnFromMaiden"]), 1)
        self.assertEqual(h.get(0x7EF3CC), 0)
        self.assertEqual(h.get(self.syms["Oracle_Twinrova_WarpPending"]), 0)

        # Case D: Post-defeat ($7EF37A & 4 != 0) -> never warps and never spawns even on trigger
        h2 = self._harness(db=0x09)
        self._stub_common_engine(h2)
        h2.rom[lorom_pc(no_xfm)] = 0x60
        h2.add_stub(spawn_target, "Blind_SpawnFromMaiden")
        h2.put(0x10, 7); h2.put(0x11, 0); h2.put16(0xA0, 0x00AC)
        h2.put(0x7EF3CA, 0x00); h2.put(0x7EF3CC, 0x06); h2.put(0x7EF37A, 0x04)
        h2.put(0x1A00, 0x5C); h2.put(0x1A14, 0x15); h2.put(0x1A28, 0x78); h2.put(0x1A3C, 0x19)
        h2.call_jsr(mover, db=0x09, max_steps=1000)
        self.assertEqual(h2.get(0x7EF3CA), 0x00)
        self.assertEqual(h2.get(0x11), 0x00)
        self.assertEqual([c for c in h2.calls if c[0] == "Blind_SpawnFromMaiden"], [])

    def test_victory_death_retry_lw_restore_hooks(self):
        # 1. Twinrova_PrizeWorldCheck ($01C715)
        h = self._harness(db=0x01)
        h.put16(0xA0, 0x00AC); h.put(0x7EF3CA, 0x40)
        h.call_jsl(self.syms["Oracle_Twinrova_PrizeWorldCheck"], db=0x01, max_steps=200)
        self.assertEqual(h.cpu.a & 0xFF, 0x00)
        self.assertTrue(h.cpu.z)
        h.put16(0xA0, 0x0004)  # Other Abyss dungeon keeps $40
        h.call_jsl(self.syms["Oracle_Twinrova_PrizeWorldCheck"], db=0x01, max_steps=200)
        self.assertEqual(h.cpu.a & 0xFF, 0x40)

        # 2. Twinrova_BossExitRestoreLW ($00F9BF) & Twinrova_OnOverworldExit ($0283E4):
        # clears $7EF3CA and GBC Link for $DB -> OW $06 (both boss exit and front-door exit)
        h2 = self._harness(db=0x00)
        h2.rom[lorom_pc(0x00F9C3)] = 0x6B  # RTL
        h2.put16(0xA0, 0x00DB); h2.put(0x7EF3CA, 0x40); h2.put(0x02B2, 0x06); h2.put(0xBC, 0x3B)
        h2.call_jsl(self.syms["Oracle_Twinrova_BossExitRestoreLW"], x=8, db=0x00, max_steps=200)
        # Won in Eon Abyss: spit-out via the room-$24 exit (OW $46); Abyss and GBC form kept.
        self.assertEqual(h2.get16(0xA0), 0x0024)
        self.assertEqual(h2.get(0x7EF3CA), 0x40)
        self.assertEqual(h2.get(0x02B2), 0x06)
        self.assertEqual(h2.get(0xBC), 0x3B)

        # Won with $7EF3CA == 0 (retry in LW): keep the old exit to OW $06 with LW restore.
        h2b = self._harness(db=0x00)
        h2b.rom[lorom_pc(0x00F9C3)] = 0x6B  # RTL
        h2b.put16(0xA0, 0x00DB); h2b.put(0x7EF3CA, 0x00); h2b.put(0x02B2, 0x06); h2b.put(0xBC, 0x3B)
        h2b.call_jsl(self.syms["Oracle_Twinrova_BossExitRestoreLW"], x=8, db=0x00, max_steps=200)
        self.assertEqual(h2b.get16(0xA0), 0x00DB)
        self.assertEqual(h2b.get(0x7EF3CA), 0x00)
        self.assertEqual(h2b.get(0x02B2), 0x00)
        self.assertEqual(h2b.get(0xBC), 0x10)

        h2_ow = self._harness(db=0x02)
        h2_ow.put16(0xA0, 0x00DB); h2_ow.put(0x8A, 0x06); h2_ow.put(0x7EF3CA, 0x40)
        h2_ow.put(0x02B2, 0x06); h2_ow.put(0xBC, 0x3B)
        h2_ow.put(self.syms["Oracle_Twinrova_RetryContinue"], 0xA5)
        h2_ow.call_jsl(self.syms["Oracle_Twinrova_OnOverworldExit"], db=0x02, max_steps=200)
        self.assertEqual(h2_ow.get(0x7EF3CA), 0x00)
        self.assertEqual(h2_ow.get(0x02B2), 0x00)
        self.assertEqual(h2_ow.get(0xBC), 0x10)
        self.assertEqual(h2_ow.get(self.syms["Oracle_Twinrova_RetryContinue"]), 0x00)
        self.assertEqual(h2_ow.get(0x7EF36F), 0xFF)

        # 3. Twinrova_RestoreLWOnGameOver ($09F51C): clears $7EF3CA & GBC Link ($02B2=0, $BC=$10) in $AC
        # Also arms Twinrova_RetryContinue=$A5 on GameOver->Continue ($10=$12,$B0=0) and flushes $0403&$20->$7EF159&$02.
        h3 = self._harness(db=0x09)
        h3.add_stub(0x02856A, "SaveHelper")
        h3.put(0x10, 0x12); h3.put(0xB0, 0x00)
        h3.put(0x1B, 1); h3.put16(0xA0, 0x00AC); h3.put(0x7EF3CA, 0x40)
        h3.put(0x7E0403, 0x20); h3.put(0x7EF159, 0x00); h3.put(0x7EF37A, 0x00)
        h3.put(0x7EF3C8, 0x00)  # SpawnPoint must never change
        h3.put(0x02B2, 0x06); h3.put(0xBC, 0x3B)
        h3.call_jsl(self.syms["Oracle_Twinrova_RestoreLWOnGameOver"], db=0x09, max_steps=200)
        self.assertEqual(h3.get(0x7EF3CA), 0x00)
        self.assertEqual(h3.get(0x02B2), 0x00)
        self.assertEqual(h3.get(0xBC), 0x10)
        self.assertEqual(h3.get(0x7EF159) & 0x02, 0x02)
        self.assertEqual(h3.get(self.syms["Oracle_Twinrova_RetryContinue"]), 0xA5)
        self.assertEqual(h3.get(0x7EF3C8), 0x00)

        # Save & Quit ($B0=1 or $10=$17) clears Twinrova_RetryContinue while still restoring LW
        h3.put(0x10, 0x17); h3.put(0xB0, 0x01); h3.put(0x7EF3CA, 0x40); h3.put(0x02B2, 0x06)
        h3.call_jsl(self.syms["Oracle_Twinrova_RestoreLWOnGameOver"], db=0x09, max_steps=200)
        self.assertEqual(h3.get(0x7EF3CA), 0x00)
        self.assertEqual(h3.get(0x02B2), 0x00)
        self.assertEqual(h3.get(self.syms["Oracle_Twinrova_RetryContinue"]), 0x00)

        # Other room keeps Abyss $40 untouched and clears D5 Continue token
        h3.put(self.syms["Oracle_Twinrova_RetryContinue"], 0xA5)
        h3.put(0x10, 0x12); h3.put(0xB0, 0x00)
        h3.put16(0xA0, 0x0004); h3.put(0x7EF3CA, 0x40); h3.put(0x02B2, 0x06); h3.put(0xBC, 0x3B)
        h3.call_jsl(self.syms["Oracle_Twinrova_RestoreLWOnGameOver"], db=0x09, max_steps=200)
        self.assertEqual(h3.get(0x7EF3CA), 0x40)
        self.assertEqual(h3.get(self.syms["Oracle_Twinrova_RetryContinue"]), 0x00)

        # 3b. D5 Boss-Threshold Continue Checkpoint ($02D8BA ContinueGate + $02DB67 D5ContinueCheckpoint)
        # ContinueGate: fresh Overworld/FileSelect load ($010A == 0) clears $A5 token -> $02D8C5
        h5 = self._harness(db=0x02)
        h5.rom[lorom_pc(0x02D8C5)] = 0x6B  # RTL stub at .fresh_entry return
        h5.rom[lorom_pc(0x02D97C)] = 0x6B  # RTL stub at .continue return
        h5.put(self.syms["Oracle_Twinrova_RetryContinue"], 0xA5)
        h5.put(0x010A, 0x00)
        h5.call_jsl(self.syms["Oracle_Twinrova_ContinueGate"], db=0x02, max_steps=200)
        self.assertEqual(h5.get(self.syms["Oracle_Twinrova_RetryContinue"]), 0x00)

        # ContinueGate: GameOver Continue ($010A != 0) clears $010A and promotes $A5 -> $5A
        h5.put(self.syms["Oracle_Twinrova_RetryContinue"], 0xA5)
        h5.put(0x010A, 0x01)
        h5.call_jsl(self.syms["Oracle_Twinrova_ContinueGate"], db=0x02, max_steps=200)
        self.assertEqual(h5.get(0x010A), 0x00)
        self.assertEqual(h5.get(self.syms["Oracle_Twinrova_RetryContinue"]), 0x5A)

        # Spit-out way back: entrance $19 (OW $46 cave) -> D5 entrance $34 only with the D5 crystal.
        for crystal, other, want in ((0x04, 0x00, 0x34), (0x03, 0x00, 0x19), (0x00, 0x00, 0x19), (0x04, 0x00, 0x34)):
            with self.subTest(crystals=crystal):
                h5.put(0x010A, 0x00); h5.put(0x010E, 0x19); h5.put(0x7EF37A, crystal)
                h5.call_jsl(self.syms["Oracle_Twinrova_ContinueGate"], db=0x02, max_steps=200)
                self.assertEqual(h5.get(0x010E), want)
        for ent in (0x34, 0x18, 0x00):
            h5.put(0x010A, 0x00); h5.put(0x010E, ent); h5.put(0x7EF37A, 0x04)
            h5.call_jsl(self.syms["Oracle_Twinrova_ContinueGate"], db=0x02, max_steps=200)
            self.assertEqual(h5.get(0x010E), ent, "other entrances untouched")

        # D5ContinueCheckpoint: $5A in D5 Ent $34 ($00DB, $040C=$12, $7EF159&$02, Crystals&$04==0)
        # -> spawns at Library $00BD NE ($1B78, $1678), keeps $0AD bomb pit ($7EF15B|$01), clears token
        h6 = self._harness(db=0x7E)
        h6.rom[lorom_pc(0x02DB6C)] = 0x6B  # RTL stub at PLB:RTS return
        h6.put(self.syms["Oracle_Twinrova_RetryContinue"], 0x5A)
        h6.put16(0xA0, 0x00DB); h6.put16(0x048E, 0x00DB)
        h6.put(0x040C, 0x12); h6.put(0x7EF37A, 0x00); h6.put(0x7EF159, 0x02); h6.put(0x7EF15B, 0x00)
        h6.put(0x04BC, 0x01); h6.put(0x7EF3C8, 0x00)
        h6.call_jsl(self.syms["Oracle_Twinrova_D5ContinueCheckpoint"], db=0x7E, mf=False, xf=True, max_steps=400)
        self.assertEqual(h6.get(self.syms["Oracle_Twinrova_RetryContinue"]), 0x00)
        self.assertEqual(h6.get(0x04BC), 0x00)
        self.assertEqual(h6.get16(0xA0), 0x00BD)
        self.assertEqual(h6.get16(0x048E), 0x00BD)
        self.assertEqual(h6.get16(0x22), 0x1B78)
        self.assertEqual(h6.get16(0x20), 0x1678)
        self.assertEqual(h6.get16(0xE0), 0x1B00)
        self.assertEqual(h6.get16(0xE6), 0x1600)
        self.assertEqual(h6.get16(0x0600), 0x1600)
        self.assertEqual(h6.get16(0x0602), 0x1600)
        self.assertEqual(h6.get16(0x0604), 0x1610)
        self.assertEqual(h6.get16(0x0606), 0x1710)
        self.assertEqual(h6.get16(0x0608), 0x1B00)
        self.assertEqual(h6.get16(0x060A), 0x1A00)
        self.assertEqual(h6.get16(0x060C), 0x1B00)
        self.assertEqual(h6.get16(0x060E), 0x1B00)
        self.assertEqual((h6.get(0xA6), h6.get(0xA7), h6.get(0xA9), h6.get(0xAA)), (0, 2, 1, 0))
        self.assertEqual(h6.get(0x7EF15B) & 0x01, 0x01)
        self.assertEqual(h6.get(0x7EF3C8), 0x00)

        # Post-defeat (Crystals & $04 != 0) or non-D5 dungeon never redirects $00DB
        h6.put(self.syms["Oracle_Twinrova_RetryContinue"], 0x5A)
        h6.put16(0xA0, 0x00DB); h6.put16(0x048E, 0x00DB)
        h6.put(0x040C, 0x12); h6.put(0x7EF37A, 0x04); h6.put(0x7EF159, 0x02)
        h6.call_jsl(self.syms["Oracle_Twinrova_D5ContinueCheckpoint"], db=0x7E, mf=False, xf=True, max_steps=400)
        self.assertEqual(h6.get16(0xA0), 0x00DB)
        self.assertEqual(h6.get(self.syms["Oracle_Twinrova_RetryContinue"]), 0x00)

        # 4. Retry Init Graphics Guarantee: Twinrova_Init runs ApplyTwinrovaGraphics iff Twinrova_GfxUploaded != $CE
        h4 = self._harness(db=0x32)
        self._stub_common_engine(h4)
        h4.put(0x7E0DD0, 9); h4.put(0x7E0E20, 0xCE); h4.put(0x7E0E50, 0x5A)
        h4.put(h4.addr("Twinrova_GfxUploaded"), 0x00)
        h4.call_jsr(self.syms["Oracle_Twinrova_Init"], x=0, db=0x32, max_steps=500)
        self.assertIn("ApplyTwinrovaGraphics", [c[0] for c in h4.calls])
        self.assertEqual(h4.get(h4.addr("Twinrova_GfxUploaded")), 0xCE)
        # Second Init (with GfxUploaded == $CE) does not re-DMA
        h4.calls.clear()
        h4.put(0x7E0D80, 0); h4.put(0x7E0EE0, 0)
        h4.call_jsr(self.syms["Oracle_Twinrova_Init"], x=0, db=0x32, max_steps=500)
        self.assertNotIn("ApplyTwinrovaGraphics", [c[0] for c in h4.calls])

    def test_native_lethal_hit_shatters_only_the_prism(self):
        for subtype, parent_hp, expected_hp in ((2, 22, 20), (3, 38, 36), (3, 2, 2)):
            with self.subTest(subtype=subtype, parent_hp=parent_hp):
                h = self._harness()
                self._stub_common_engine(h)
                h.put(0x0DD0, 9)
                h.put(0x0E20, 0xCE)
                h.put(0x0E50, parent_hp)
                h.put(0x0B6B, 2)
                h.call_jsr(h.addr("Twinrova_SpawnSubSprite"), a=subtype)
                slot = 15
                self.assertEqual(h.get(0x0E30 + slot), subtype)
                self.assertEqual(h.get(0x0B6B + slot) & 2, 0)
                # Six HP, eight queued damage. Execute the native damage path.
                h.put(0x0CE2 + slot, 8)
                h.call_jsr(0x06EEC8, x=slot, db=6)
                self.assertEqual(h.get(0x0DD0 + slot), 6)
                h.call_jsl(h.addr("Twinrova_Dispatch"), x=slot)
                self.assertEqual(h.get(0x0DD0 + slot), 0)
                self.assertEqual(h.get(0x0E50), expected_hp)
                self.assertEqual(h.get(0x0DD0), 9)
                self.assertEqual(h.get(0x0B6B) & 2, 2)
                self.assertEqual(h.get(h.addr("Twinrova_PrismCool")), 180)

    def test_heart_drop_at_south_wall(self):
        # Enter at the native $CE-only tail with the allocated heart in Y.
        # Source Y is the dying sprite's ground position before the +16 offset.
        cases = (
            (0x00AC, 0x1935, 0x15CF, 0x1978, 0x1588),  # stranded (309,479)
            (0x00AC, 0x1943, 0x15B9, 0x1943, 0x15C9),  # reachable (323,457)
            (0x00AC, 0x1935, 0x15C7, 0x1935, 0x15D7),  # last row before wall
            (0x00AC, 0x1935, 0x15C8, 0x1978, 0x1588),  # first pixel in wall
            (0x01AC, 0x1935, 0x15F8, 0x1935, 0x1608),  # room guard + carry
        )
        for room, x, y, expected_x, expected_y in cases:
            with self.subTest(room=room, x=x, y=y):
                h = self._harness(db=0x09)
                slot = 10
                h.put16(0xA0, room)
                h.put16(0x02, y)
                h.put(0x0D10 + slot, x & 0xFF)
                h.put(0x0D30 + slot, x >> 8)
                h.call_jsr(0x09EE86, x=3, y=slot, db=0x09)
                actual_x = h.get(0x0D10 + slot) | h.get(0x0D30 + slot) << 8
                actual_y = h.get(0x0D00 + slot) | h.get(0x0D20 + slot) << 8
                self.assertEqual((actual_x, actual_y), (expected_x, expected_y))
                self.assertEqual((h.cpu.x, h.cpu.y), (3, slot))

    def test_dual_witch_mirage_and_prism_sequence(self):
        h = self._harness(db=0x32)
        self._stub_common_engine(h)
        h.put(0x10, 7); h.put(0x11, 0); h.put16(0xA0, 0x00AC); h.put(0x7EF3CA, 0x40)
        h.put(0x7E0403, 0x20)
        # Setup Main Twinrova in slot 0 at (X=$19A0, Y=$1590), Act 1 Kotake ($09), HP $50
        h.put(0x7E0DD0, 9); h.put(0x7E0E20, 0xCE); h.put(0x7E0E30, 0); h.put(0x7E0E50, 0x50)
        h.put(0x7E0D10, 0xA0); h.put(0x7E0D30, 0x19)
        h.put(0x7E0D00, 0x90); h.put(0x7E0D20, 0x15)
        h.put(0x7E0D80, 9)  # Action 9 KotakeMode
        h.put(0x7E0EE0, 0x40)

        h.call_jsr(self.syms["Oracle_Twinrova_SequenceTick"], x=0, db=0x32, max_steps=1500)
        self.assertEqual(h.get(self.syms["Oracle_Twinrova_SeqPhase"]) & 0x01, 1)
        mirage_slots = [s for s in range(1, 16) if h.get(0x7E0DD0 + s) == 9 and h.get(0x7E0E30 + s) == 1]
        self.assertEqual(len(mirage_slots), 1)
        ms = mirage_slots[0]
        self.assertEqual(h.get(0x7E0E50 + ms), 0x0A)
        # Mirage spawns mirrored across center ($32F8 - $19A0 = $1958, $2AD8 - $1590 = $1548)
        mx = h.get(0x7E0D10 + ms) | (h.get(0x7E0D30 + ms) << 8)
        my = h.get(0x7E0D00 + ms) | (h.get(0x7E0D20 + ms) << 8)
        self.assertEqual((mx, my), (0x1958, 0x1548))

        # Step Mirage AI one tick -> stays active & fires/tracks cleanly
        h.call_jsr(self.syms["Oracle_Twinrova_SubSprite_Main"], x=ms, db=0x32, max_steps=800)
        self.assertEqual(h.get(0x7E0DD0 + ms), 9)

        # Shatter Mirage (HP = 0) -> despawns, deals -4 resonance feedback HP ($50 -> $4C) to Main slot 0
        h.put(0x7E0E50 + ms, 0)
        h.call_jsr(self.syms["Oracle_Twinrova_SubSprite_Main"], x=ms, db=0x32, max_steps=800)
        self.assertEqual(h.get(0x7E0DD0 + ms), 0)
        self.assertEqual(h.get(0x7E0E50), 0x4C)

        # Act 2 Fusion ($0B) despawns any live Mirage cleanly
        h.put(0x7E0DD0 + ms, 9); h.put(0x7E0E30 + ms, 1)
        h.put(0x7E0D80, 0x0B)
        h.call_jsr(self.syms["Oracle_Twinrova_SequenceTick"], x=0, db=0x32, max_steps=800)
        self.assertEqual(h.get(0x7E0DD0 + ms), 0)

        # Act 3: spawn Twin Elemental Prisms ($02 Fire, $03 Ice) + check exact 180-deg opposition
        h.put(0x7E0E90, 2)   # SprMiscD = 2 (Act 3)
        h.put(0x7E0EC0, 1)   # SprMiscF = 1 (post cast 1)
        h.put(0x7E0D80, 1)   # Action = MoveState
        h.put(0x7E0E50, 0x28)
        h.put(self.syms["Oracle_Twinrova_SeqAngle"], 0)
        h.put(self.syms["Oracle_Twinrova_PrismCool"], 0)
        h.call_jsr(self.syms["Oracle_Twinrova_SequenceTick"], x=0, db=0x32, max_steps=1500)
        fire_slots = [s for s in range(1, 16) if h.get(0x7E0DD0 + s) == 9 and h.get(0x7E0E30 + s) == 2]
        ice_slots = [s for s in range(1, 16) if h.get(0x7E0DD0 + s) == 9 and h.get(0x7E0E30 + s) == 3]
        self.assertEqual((len(fire_slots), len(ice_slots)), (1, 1))
        fs, islot = fire_slots[0], ice_slots[0]

        h.call_jsr(self.syms["Oracle_Twinrova_SubSprite_Main"], x=fs, db=0x32, max_steps=800)
        h.call_jsr(self.syms["Oracle_Twinrova_SubSprite_Main"], x=islot, db=0x32, max_steps=800)
        fx = h.get(0x7E0D10 + fs) | (h.get(0x7E0D30 + fs) << 8)
        fy = h.get(0x7E0D00 + fs) | (h.get(0x7E0D20 + fs) << 8)
        ix = h.get(0x7E0D10 + islot) | (h.get(0x7E0D30 + islot) << 8)
        iy = h.get(0x7E0D00 + islot) | (h.get(0x7E0D20 + islot) << 8)
        # Exact 180-deg opposition around Main (0x19A0, 0x1590) -> midpoint equals Main!
        self.assertEqual((fx + ix, fy + iy), (0x19A0 * 2, 0x1590 * 2))
        self.assertGreater(abs(fx - 0x19A0) + abs(fy - 0x1590), 20)

        # During PrepareAttack ($04), radius expands by +50%
        h.put(0x7E0D80, 4)
        h.put(self.syms["Oracle_Twinrova_SeqAngle"], 0)
        h.call_jsr(self.syms["Oracle_Twinrova_SubSprite_Main"], x=fs, db=0x32, max_steps=800)
        fx_exp = h.get(0x7E0D10 + fs) | (h.get(0x7E0D30 + fs) << 8)
        self.assertEqual(fx_exp - 0x19A0, 48)

        # Shattering Ice Prism sets Twinrova_PrismCool = $B4 & reduces slot 0 HP by 2
        h.put(0x7E0E50 + islot, 0)
        h.call_jsr(self.syms["Oracle_Twinrova_SubSprite_Main"], x=islot, db=0x32, max_steps=800)
        self.assertEqual(h.get(0x7E0DD0 + islot), 0)
        self.assertEqual(h.get(self.syms["Oracle_Twinrova_PrismCool"]), 0xB4)
        self.assertEqual(h.get(0x7E0E50), 0x26)

        # Main Twinrova death (CheckIfDead with HP = 0) cleans up all remaining prisms/helpers
        # and arms native $09ED9F boss explosion timers ($0D90=0, $0DF0=$FF, $0EF0=$FF)!
        h.put(0x7E0E50, 0); h.put(0x7E0D80, 1)
        h.call_jsr(self.syms["Oracle_Sprite_Twinrova_CheckIfDead"], x=0, db=0x32, max_steps=800)
        self.assertEqual(h.get(0x7E0DD0), 4)
        self.assertEqual(h.get(0x7E0D90), 0)
        self.assertEqual(h.get(0x7E0DF0), 0xFF)
        self.assertEqual(h.get(0x7E0EF0), 0xFF)
        self.assertEqual(h.get(0x7E0DD0 + fs), 0)
        self.assertIn("Sprite_KillFriends", [c[0] for c in h.calls])


if __name__ == "__main__":
    unittest.main()
