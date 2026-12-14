#!/usr/bin/env python3
"""Track 6 source contracts for the Minish latch and the enemy fixes.

The compiled OAM bytes for the octorok split are executed by
Tests/test_custom_sprite_death_audit.py (same draw entry). This file locks
the control-flow contracts those bytes do not show: the 16x16 portal hold,
the two-walkable-quadrant $65 rule, the single gated Lupo pad ($0B), the
probe chase signal, and the thunder-bolt wall test.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bosses_sfx_polish import (  # noqa: E402
    CpuHarness,
    find_asar,
    get_lakesnes_lib,
    parse_sym,
)

ROOT = Path(__file__).resolve().parents[1]


def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class MinishAndEnemyFixContracts(unittest.TestCase):
    def test_minish_portal_holds_for_the_whole_16x16(self) -> None:
        masks = _text("Masks/mask_routines.asm")
        hold = masks.split("MinishPortal_StillOnPortal:", 1)[1].split("MinishPortal_Tick:", 1)[0]
        self.assertIn("CMP.w #$0064", hold)
        self.assertIn("MinishPortal_ReadQuadrant", hold)
        maintain = masks.split("MinishPortal_Maintain:", 1)[1].split("Minish_GetTileType", 1)[0]
        self.assertIn("JSR MinishPortal_StillOnPortal", maintain)
        self.assertLess(
            maintain.index("JSR MinishPortal_StillOnPortal"),
            maintain.index("INC.w MinishPortalTimer"),
        )

    def test_minish_tile_needs_two_walkable_quadrants(self) -> None:
        # e7a65fd68 (scawful, 2026-11-22): a tile passes when at least two
        # quadrants are walkable ($65/$48/$00) and the rest are solid $01/$02.
        # Single-corner mixed tiles such as Abyss $330 still block every form.
        form = _text("Masks/minish_form.asm")
        checker = form.split("LinkState_CheckMinishTile:", 1)[1].split("CheckForMinishLift:", 1)[0]
        self.assertIn("JSL MinishTile_AllQuadrants", checker)
        self.assertLess(checker.index("BCC .blocked"), checker.index("TSB $0343"))
        masks = _text("Masks/mask_routines.asm")
        scan = masks.split("MinishTile_AllQuadrants:", 1)[1].split("MinishPortal_StillOnPortal:", 1)[0]
        self.assertIn("AND.w #$FFF0", scan)
        self.assertIn("AND.w #$FFFE", scan)
        self.assertIn("JSR MinishPortal_ReadQuadrant", scan)
        self.assertNotIn("MinishTile_ReadQuadrant:", masks)
        self.assertIn("CMP.w #$0065", scan)
        self.assertIn("CMP.w #$0048", scan)
        self.assertIn("CMP.w #$0000", scan)
        self.assertIn("CPY.w #$0002 : BCC .no", scan)
        self.assertIn("JSL MinishPortal_GetTileType", masks)

    def test_minish_tile_all_quadrants_compiled_bridge_vs_solid(self) -> None:
        lib = get_lakesnes_lib()
        asar = find_asar()
        if lib is None or asar is None:
            self.skipTest("LakeSnes or asar unavailable")

        masks = _text("Masks/mask_routines.asm")
        start = masks.index("MinishTile_AllQuadrants:")
        end = masks.index("MinishPortal_Tick:", start)
        routine_src = masks[start:end]

        # Stub MinishPortal_GetTileType ($00882E) reading a 4-byte quadrant table at $7E1F00:
        # index = ((DP $00 & 8) >> 2) | (DP $02 & 1) -> 0=TL, 1=TR, 2=BL, 3=BR.
        # Matches real Overworld_GetTileTypeAtLocation ($00882E): rejects wrong X/8
        # (non-$0024) as solid $02 and clobbers DP $06 ($0934) plus YH via SEP #$30.
        harness_asm = f"""
lorom
MinishPortal_GetTileType = $00882E
org $00882E
Stub_00882E:
  PHP
  REP #$20
  LDA.b $02 : AND.w #$FFFE : CMP.w #$0024 : BEQ .valid_x
    LDA.w #$0934 : STA.b $06
    SEP #$30
    LDA.b #$02
    PLP
    RTL
  .valid_x
  SEP #$30
  LDA.b $00 : AND.b #$08 : LSR #2
  STA.b $0F
  LDA.b $02 : AND.b #$01 : ORA.b $0F
  TAX
  LDA.w $1F00, X
  PHA
  REP #$30
  LDA.w #$0934 : STA.b $06
  SEP #$30
  PLA
  PLP
  RTL

org $3A8000
{routine_src}

Call_StillOnPortal:
  JSR MinishPortal_StillOnPortal
  RTL
"""
        with tempfile.TemporaryDirectory(prefix="oos-minish-quad-") as td:
            tmp = Path(td)
            asm_p = tmp / "minish_quad.asm"
            rom_p = tmp / "minish_quad.sfc"
            sym_p = tmp / "minish_quad.sym"
            rom_p.write_bytes(bytes(0x40 * 0x8000))
            asm_p.write_text(harness_asm, encoding="utf-8")
            res = subprocess.run(
                [asar, "--no-title-check", "--fix-checksum=off", "--symbols=wla",
                 f"--symbols-path={sym_p}", str(asm_p), str(rom_p)],
                capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, f"asar failed:\n{res.stdout}\n{res.stderr}")
            rom = rom_p.read_bytes()
            labels = parse_sym(sym_p)

        fn = labels["MinishTile_AllQuadrants"]
        cases = [
            ("pure_minish_0416",       (0x65, 0x65, 0x65, 0x65), True),
            ("toadstool_bridge_041F",  (0x48, 0x65, 0x48, 0x65), True),
            ("toadstool_bridge_0113",  (0x65, 0x48, 0x65, 0x48), True),
            ("ground_and_minish",      (0x00, 0x65, 0x00, 0x65), True),
            ("lost_woods_edge_0033",   (0x02, 0x65, 0x02, 0x65), True),
            ("lost_woods_edge_0069",   (0x65, 0x02, 0x65, 0x02), True),
            ("abyss_solid_mixed_0330", (0x02, 0x02, 0x02, 0x65), False),
            ("water_mixed_0069",       (0x08, 0x65, 0x08, 0x65), False),
            ("pit_mixed",              (0x20, 0x65, 0x65, 0x65), False),
        ]
        for label, quads, want_carry in cases:
            with self.subTest(tile=label):
                h = CpuHarness(lib, rom, labels, default_db=0x00)
                h.put(0x7E001B, 0x00)  # outdoors
                for idx, val in enumerate(quads):
                    h.put(0x7E1F00 + idx, val)
                # Probe from bottom-right quadrant to confirm 16x16 origin masking
                h.put16(0x7E0000, 0x0128)  # Y = $0128 -> masked to $0120
                h.put16(0x7E0002, 0x0025)  # X/8 = $0025 -> masked to $0024
                h.put16(0x7E0006, 0xBEEF)
                h.call_jsl(fn, db=0x00, mf=False, xf=False)
                self.assertEqual(bool(h.cpu.c), want_carry, f"{label}: quads={quads}")
                self.assertEqual(h.get16(0x7E0000), 0x0128)
                self.assertEqual(h.get16(0x7E0002), 0x0025)
                self.assertEqual(h.get16(0x7E0006), 0xBEEF)

        # MinishPortal_StillOnPortal: $64 only in quadrant 0 (checked LAST in X=3..0 loop)
        # must return Carry=1 despite $00882E clobbering DP $06 on X=3,2,1.
        hold_fn = labels["Call_StillOnPortal"]
        for label, quads, want_hold in (
            ("portal_q0_078D_style", (0x64, 0x00, 0x00, 0x00), True),
            ("portal_q2_078D",       (0x00, 0x00, 0x64, 0x00), True),
            ("no_portal",            (0x65, 0x65, 0x65, 0x65), False),
        ):
            with self.subTest(hold=label):
                h = CpuHarness(lib, rom, labels, default_db=0x00)
                h.put(0x7E001B, 0x00)
                for idx, val in enumerate(quads):
                    h.put(0x7E1F00 + idx, val)
                h.put16(0x7E0020, 0x0110)  # +$10 -> $0120
                h.put16(0x7E0022, 0x0120)  # +8 & $FFF0 >> 3 -> $0024
                h.call_jsl(hold_fn, db=0x3A, mf=True, xf=True)
                self.assertEqual(bool(h.cpu.c), want_hold, f"{label}: quads={quads}")

    def test_ow28_minish_cell_form_and_time_invariance_compiled(self) -> None:
        """L583: OW $28 Tile16 (24,18) [$65,$65,$01,$01] blocks Human ($00) and
        passes Minish ($05) identically across day/night TimeState.Hours and
        left/right entry probes (i11 passed as Minish, i40 blocked as Human).
        """
        lib = get_lakesnes_lib()
        asar = find_asar()
        if lib is None or asar is None:
            self.skipTest("LakeSnes or asar unavailable")

        form_asm = _text("Masks/minish_form.asm")
        check_start = form_asm.index("LinkState_CheckMinishTile:")
        check_end = form_asm.index("CheckForMinishLift:", check_start)
        check_src = form_asm[check_start:check_end]

        masks_asm = _text("Masks/mask_routines.asm")
        mask_start = masks_asm.index("MinishTile_AllQuadrants:")
        mask_end = masks_asm.index("MinishPortal_Tick:", mask_start)
        mask_src = masks_asm[mask_start:mask_end]

        d3_asm = _text("Dungeons/d3_prison_hall.asm")
        allow_start = d3_asm.index("D3Prison_AllowMinishOrMooshTile:")
        allow_end = d3_asm.index("pushpc", allow_start)
        allow_src = d3_asm[allow_start:allow_end]

        # Stub Overworld_GetTileTypeAtLocation ($00882E) for OW $28 Tile16 (24,18):
        # world origin Y=$0B20 (2560 + 18*16), X/8=$0030 (384/8). Uses $1F04 as
        # scratch (never touching DP $0E/$0F collision mask), clobbers DP $06
        # ($0934), and runs SEP #$30 like the real vanilla routine.
        harness_asm = f"""
lorom
MinishPortal_GetTileType = $00882E
org $00882E
Stub_00882E:
  PHP
  REP #$20
  LDA.b $00 : AND.w #$FFF0 : CMP.w #$0B20 : BNE .bad_coord
  LDA.b $02 : AND.w #$FFFE : CMP.w #$0030 : BEQ .valid_coord
.bad_coord
    LDA.w #$0934 : STA.b $06
    SEP #$30
    LDA.b #$02
    PLP
    RTL
.valid_coord
  SEP #$30
  LDA.b $00 : AND.b #$08 : LSR #2
  STA.w $1F04
  LDA.b $02 : AND.b #$01 : ORA.w $1F04
  TAX
  LDA.w $1F00, X
  PHA
  REP #$30
  LDA.w #$0934 : STA.b $06
  SEP #$30
  PLA
  PLP
  RTL

org $0993C2
  RTL

org $07F8A0
{check_src}

org $3A8000
{mask_src}

org $558000
D3Prison_IsTinyPrisonGap:
  CLC : RTL
{allow_src}
"""
        with tempfile.TemporaryDirectory(prefix="oos-ow28-minish-") as td:
            tmp = Path(td)
            asm_p = tmp / "ow28_minish.asm"
            rom_p = tmp / "ow28_minish.sfc"
            sym_p = tmp / "ow28_minish.sym"
            rom_p.write_bytes(bytes(0x60 * 0x8000))
            asm_p.write_text(harness_asm, encoding="utf-8")
            res = subprocess.run(
                [asar, "--no-title-check", "--fix-checksum=off", "--symbols=wla",
                 f"--symbols-path={sym_p}", str(asm_p), str(rom_p)],
                capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, f"asar failed:\n{res.stdout}\n{res.stderr}")
            rom = rom_p.read_bytes()
            labels = parse_sym(sym_p)

        check_fn = labels["LinkState_CheckMinishTile"]
        probe_mask = 0x0002  # TileDetect_Movement_Horizontal probe 2 ($07CE6E)
        probe_y = 0x0B20     # Link Y=2832 ($0B10) + $10 = 2848 (top row of Tile16 row 18)

        # TimeState ($7EE000..$7EE005): i11 day 2:44pm ($0E) vs i40 night 7:26pm ($13)
        time_states = (
            ("day_i11_14h44", 0x0E, 44, 0x01),
            ("night_i40_19h26", 0x13, 26, 0x03),
        )
        # Approach probes: leftward from X=408 hits TR ($0031), rightward from X=368 hits TL ($0030)
        approaches = (
            ("leftward_i11_tr", 0x0031, 0x02),
            ("rightward_i40_tl", 0x0030, 0x01),
        )
        tile_cases = (
            # Example (i40 night block) + i11 day Minish pass on OW $28 (24,18)
            ("ow28_24_18_human_blocked", (0x65, 0x65, 0x01, 0x01), 0x00, False),
            ("ow28_24_18_minish_passes", (0x65, 0x65, 0x01, 0x01), 0x05, True),
            # Control: full-$65 platform lets Minish through in both states, blocks Human
            ("ctrl_full65_minish_passes", (0x65, 0x65, 0x65, 0x65), 0x05, True),
            ("ctrl_full65_human_blocked", (0x65, 0x65, 0x65, 0x65), 0x00, False),
            # Negative control: single-corner mixed solid ($330) blocks every form
            ("neg_mixed330_minish_blocked", (0x02, 0x02, 0x02, 0x65), 0x05, False),
            ("neg_mixed330_human_blocked", (0x02, 0x02, 0x02, 0x65), 0x00, False),
        )

        for time_label, hours, minutes, phase in time_states:
            for dir_label, probe_x8, dpad in approaches:
                for case_label, quads, form, want_pass in tile_cases:
                    with self.subTest(time=time_label, approach=dir_label, case=case_label):
                        h = CpuHarness(lib, rom, labels, default_db=0x07)
                        h.put(0x7E001B, 0x00)      # outdoors
                        h.put(0x7E008A, 0x28)      # OW area $28
                        h.put(0x7EE000, hours)     # TimeState.Hours
                        h.put(0x7EE001, minutes)   # TimeState.Minutes
                        h.put(0x7EE005, phase)     # TimeState.GfxLastPhase
                        h.put(0x7E02B2, form)      # CurrentForm ($00=Human, $05=Minish)
                        h.put(0x7E02B3, 0xA5)      # sentinel high byte; must be masked off
                        h.put(0x7E00F0, dpad)      # d-pad held for PassThroughCue
                        h.put(0x7E001A, 0x00)      # frame counter mod 16 == 0
                        for idx, val in enumerate(quads):
                            h.put(0x7E1F00 + idx, val)
                        h.put16(0x7E0000, probe_y)
                        h.put16(0x7E0002, probe_x8)
                        h.put16(0x7E0006, 0x0065)  # TileDetection_Execute_overworld $06
                        h.put16(0x7E000A, probe_mask)
                        h.put16(0x7E000E, 0x0000)
                        h.put16(0x7E0343, 0x0000)

                        h.call_jsr(check_fn, db=0x07, mf=False, xf=False)

                        if want_pass:
                            self.assertEqual(h.get16(0x7E000E), 0x0000, "unexpected block bit")
                            self.assertEqual(h.get16(0x7E0343), probe_mask, "expected pass-through bit")
                        else:
                            self.assertEqual(h.get16(0x7E000E), probe_mask, "expected block bit")
                            self.assertEqual(h.get16(0x7E0343), 0x0000, "unexpected pass-through bit")
                        self.assertFalse(h.cpu.mf, "M=16 must be preserved")
                        self.assertFalse(h.cpu.xf, "X=16 must be preserved")
                        self.assertEqual(h.get16(0x7E0000), probe_y)
                        self.assertEqual(h.get16(0x7E0002), probe_x8)
                        self.assertEqual(h.get16(0x7E0006), 0x0065)
                        self.assertEqual(h.get(0x7EE000), hours)


    def test_only_the_fortress_breach_pad_is_gated(self) -> None:
        # decisions.org snowpeak-pad-approach-20261124 superseded the
        # September return-only volcano rule; scawful's 03a2e87f6
        # (2026-12-03) lets Snowpeak $03/$07 use the ordinary pad path and
        # keeps only LW $0B -> DW $4B behind FinaleBreach_IsUnlocked.
        src = _text("Overworld/lupo_pad_gate.asm")
        body = src.split("LupoPadGate_Check:", 1)[1].split("\n}", 1)[0]
        self.assertIn("CMP.b #$0B : BNE .warp", body)
        self.assertLess(
            body.index("CMP.b #$0B : BNE .warp"),
            body.index("JSL FinaleBreach_IsUnlocked : BCS .warp"),
        )
        self.assertLess(
            body.index("JSL FinaleBreach_IsUnlocked : BCS .warp"),
            body.index(".refuse"),
        )
        self.assertNotIn("CMP.b #$03", body)
        self.assertNotIn("CMP.b #$07", body)

    def test_pedestal_comment_matches_fortress_compare(self) -> None:
        src = _text("Sprites/Objects/pedestal.asm")
        self.assertIn("Map 4B", src.split("PedestalPlaque:", 1)[0])
        self.assertNotIn("Map 5E", src)
        # c8450ce8d (2026-12-06) replaced the CMP chain with an indexed
        # area table; $4B must select the Fortress message.
        self.assertIn("CMP.l PedestalPlaque_Areas, X : BEQ .matched", src)
        areas_line = src.split("PedestalPlaque_Areas:", 1)[1].split("PedestalPlaque_Areas_End:", 1)[0]
        areas = [int(tok.strip().lstrip("$"), 16)
                 for tok in areas_line.strip().removeprefix("db").split(",")]
        msgs = [line.split(";", 1)[0].split()[1]
                for line in src.split("PedestalPlaque_Messages:", 1)[1].splitlines()
                if line.strip().startswith("dw ")]
        self.assertEqual(len(areas), len(msgs))
        self.assertNotIn(0x5E, areas)
        self.assertEqual(msgs[areas.index(0x4B)], "!PedestalMsg_Fortress")

    def test_octoboss_medallion_uses_the_sprite_placement(self) -> None:
        src = _text("Sprites/Bosses/octoboss.asm")
        alt = src.split("SpawnMedallionAlt:", 1)[1]
        self.assertIn("JSL $09AE64", alt)
        self.assertNotIn("LDA.b #$DC", alt)
        self.assertNotIn("LDA.b #$F7", alt)

    def test_octorok_draw_split_and_live_allocation(self) -> None:
        src = _text("Sprites/Enemies/octorok.asm")
        long_body = src.split("Sprite_Octorok_Long:", 1)[1].split("Sprite_Octorok_Draw:", 1)[0]
        self.assertIn("LDA.w SprNbrOAM, X : PHA", long_body)
        self.assertIn("PLA : STA.w SprNbrOAM, X", long_body)
        draw = src.split("Sprite_Octorok_Draw:", 1)[1].split("Sprite_Octorok_DrawKalyxo:", 1)[0]
        self.assertIn("JSR Sprite_Octorok_DrawKalyxo", draw)
        self.assertIn("JSR Sprite_Octorok_DrawAbyss", draw)
        self.assertIn("JSL Sprite_PrepOamCoord : BCC .on_screen", draw)
        self.assertIn("ORA.b #$01", draw)
        self.assertIn("ORA.b #$02", draw)
        shoot = src.split("Octorock_ShootEmUp:", 1)[1].split("Sprite_WaterOctorok_Main:", 1)[0]
        self.assertIn("LDA.w SprTimerD, X : BNE .four_ways_active", shoot)
        self.assertLess(shoot.index("STA.w SprTimerD, X"), shoot.index("\n  .four_ways_active"))
        abyss = src.split("Sprite_Octorok_DrawAbyss:", 1)[1].split("Sprite_Octorok_DrawTiles:", 1)[0]
        self.assertIn("STA.b $0B", abyss)
        tiles = src.split("Sprite_Octorok_DrawTiles:", 1)[1]
        self.assertIn("LDA.b $0B : BEQ .keep_priority", tiles)

    def test_booki_and_darknut_keep_raycaster_probe(self) -> None:
        booki = _text("Sprites/Enemies/booki.asm")
        self.assertIn("JSL Probe_CheckTileSolidity", booki)
        self.assertNotIn("Sprite_SpawnProbeAlways_long", booki)

        dark = _text("Sprites/Enemies/darknut.asm")
        self.assertIn("JSL Probe_CheckTileSolidity", dark)
        self.assertNotIn("Sprite_SpawnProbeAlways_long", dark)

    def test_thunder_bolt_ignores_non_wall_tiles_during_grace(self) -> None:
        # 818b6a448 (2026-12-07) moved the bolt into the FastROM kernel
        # (ThunderBolt_Fast + ThunderGhost_ProbeOffset) and packed the draw
        # tables; the grace window, wall test and bolt geometry are unchanged.
        src = _text("Sprites/Enemies/thunder_ghost.asm")
        fly = src.split("ThunderBolt_Fast:", 1)[1].split("ThunderGhost_MoveXY:", 1)[0]
        self.assertIn("LDA.w SprTimerC, X : BNE .done", fly)
        self.assertLess(fly.index("LDA.w SprTimerC, X : BNE .done"),
                        fly.index("JSL ThunderGhost_ProbeOffset"))
        self.assertNotIn("Sprite_CheckTileCollision", src)
        wall = src.split("ThunderGhost_ProbeOffset:", 1)[1].split("\n}", 1)[0]
        self.assertIn("JSL Probe_CheckTileSolidity", wall)
        self.assertIn("LDA.w $0FA5 : CMP.b #$09 : BEQ .open", wall)
        spawn = src.split("ThunderGhost_SpawnBolt:", 1)[1].split("\n}", 1)[0]
        self.assertIn("ADC.b #$0C : STA.w SprTimerC, Y", spawn)

        # Bolt frames 6-9: packed +16-biased (y<<8)|x words and (prop<<8)|chr
        # words. Same tiles as the pre-818b6a448 x/y/chr tables (emission
        # order changed): (x, y, chr).
        def words(label: str, frame: int) -> list[int]:
            rows = [line.split(";", 1)[0] for line in
                    src.split(f"  .{label}\n", 1)[1].splitlines()
                    if line.strip().startswith("dw ")]
            return [int(w.strip().lstrip("$"), 16)
                    for w in rows[frame].strip().removeprefix("dw").split(",")]

        expected = {
            6: {(0, 0, 0x28), (4, 12, 0x2A), (-4, 8, 0x2B)},
            7: {(0, 0, 0x28), (4, 12, 0x2A), (12, 8, 0x2B)},
            8: {(0, 0, 0x28), (4, -4, 0x2A), (-4, 0, 0x2B)},
            9: {(0, 0, 0x28), (4, -4, 0x2A), (12, 0, 0x2B)},
        }
        for frame, tiles in expected.items():
            got = {((xy & 0xFF) - 16, (xy >> 8) - 16, cp & 0xFF)
                   for xy, cp in zip(words("tile_xy", frame), words("tile_cp", frame))}
            self.assertEqual(got, tiles, f"bolt frame {frame}")


if __name__ == "__main__":
    unittest.main()
