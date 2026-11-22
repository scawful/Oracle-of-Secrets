"""Unit and integration tests for Scripts/Build/check_overworld_tile_integrity.py
and Scripts/Build/check_overworld_seams.py edge-guard path resolution.
"""
from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
for _rel in ("Scripts/Build", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import check_overworld_tile_integrity as coti  # noqa: E402

UNIFIED_ROM = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-swarm-20261122/unified-sky/oos_unified_sky_playable.sfc"
)
FIXED_ROM = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-swarm-20261122/cloud-cliffs/work_fixed/oos_unified_sky_fixed.sfc"
)


class EdgeGuardAndBppTests(unittest.TestCase):
    """Tests that do not require an external ROM file."""

    def test_check_overworld_seams_loads_real_special_overworld_edge_guard(self) -> None:
        perms = cos.load_lyra_edge_permissions(ROOT)
        self.assertEqual(len(perms), 64)
        # Verify updated Sky archipelago masks from Overworld/special_overworld/edge_guard.asm
        self.assertEqual(perms[0x84 - 0x80], cos.EG_R)
        self.assertEqual(perms[0x85 - 0x80], cos.EG_L | cos.EG_R | cos.EG_D)
        self.assertEqual(perms[0x86 - 0x80], cos.EG_L | cos.EG_D)
        self.assertEqual(perms[0x87 - 0x80], cos.EG_D)
        self.assertEqual(perms[0x8C - 0x80], cos.EG_R)
        self.assertEqual(perms[0x8D - 0x80], cos.EG_R | cos.EG_L | cos.EG_U)
        self.assertEqual(perms[0x8E - 0x80], cos.EG_R | cos.EG_L | cos.EG_U)
        self.assertEqual(perms[0x8F - 0x80], cos.EG_L | cos.EG_U)

    def test_bpp_of_overworld_sheet_keeps_oosg_df_fe_as_3bpp(self) -> None:
        self.assertEqual(coti.bpp_of_overworld_sheet(113), 2)
        self.assertEqual(coti.bpp_of_overworld_sheet(114), 2)
        for sid in range(218, 223):
            self.assertEqual(coti.bpp_of_overworld_sheet(sid), 2)
        for sid in range(0xDF, 0xFF):
            self.assertEqual(coti.bpp_of_overworld_sheet(sid), 3, f"sheet 0x{sid:02X} must be 3bpp")

    def test_sky_tile_types_asm_seals_bridge_rails_and_bollards(self) -> None:
        asm_path = ROOT / "Overworld" / "sky_tile_types.asm"
        sky_tt = coti.parse_asm_tile_type_table(asm_path, "SkyTileTypes")
        west_tt = coti.parse_asm_tile_type_table(asm_path, "SkyTileTypes_WestLanding")
        for label, tbl in (("SkyTileTypes", sky_tt), ("SkyTileTypes_WestLanding", west_tt)):
            self.assertEqual(tbl[0x030], 0x01, f"{label}[$030] (0x8E2/8E3/8EA/8ED bollard) must be solid $01")
            self.assertEqual(tbl[0x16C], 0x01, f"{label}[$16C] (0x317 north rail) must be solid $01")
            self.assertEqual(tbl[0x16D], 0x01, f"{label}[$16D] (0x317 north rail) must be solid $01")
            # Preserve pit void chars
            self.assertEqual(tbl[0x0B6], 0x20, f"{label}[$0B6] void must remain pit $20")
            self.assertEqual(tbl[0x1E3], 0x20, f"{label}[$1E3] void must remain pit $20")


@unittest.skipUnless(UNIFIED_ROM.is_file(), "Unified Sky scratch ROM required for ROM-backed mutation tests")
class OverworldTileIntegrityRomTests(unittest.TestCase):
    """Fail-closed mutation tests + real unified Sky ROM verification."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.raw_unified = UNIFIED_ROM.read_bytes()
        # Build an in-memory fixed copy (exact 6 bytes in compiled SkyTileTypes tables)
        aud = coti.OverworldTileIntegrityAuditor(cls.raw_unified, root=ROOT)
        cls.oosg = aud.oosg
        # Locate compiled table offsets via $00886E JSL
        tgt = (
            cls.raw_unified[coti.PC_SKY_TT_HOOK + 1]
            | (cls.raw_unified[coti.PC_SKY_TT_HOOK + 2] << 8)
            | (cls.raw_unified[coti.PC_SKY_TT_HOOK + 3] << 16)
        )
        tpc = coti.snes_to_pc(tgt)
        code = cls.raw_unified[tpc:tpc + 0x160]
        exits = [
            code[i + 2] | (code[i + 3] << 8) | (code[i + 4] << 16)
            for i in range(len(code) - 6)
            if code[i] == 0x28 and code[i + 1] == 0xBF and code[i + 5] == 0x6B
        ]
        non_v = [a for a in exits if a != 0x0E9459]
        west_snes = next(a for a in non_v if (a + 0x201) in non_v)
        sky_snes = west_snes + 0x201
        cls.west_pc = coti.snes_to_pc(west_snes)
        cls.sky_pc = coti.snes_to_pc(sky_snes)

        fixed = bytearray(cls.raw_unified)
        for base_pc in (cls.west_pc, cls.sky_pc):
            for ch in (0x030, 0x16C, 0x16D):
                fixed[base_pc + ch] = 0x01
        cls.fixed_unified = bytes(fixed)

    def _set_tile16_quad(self, aud: coti.OverworldTileIntegrityAuditor, tid: int, quad: int, new_word: int) -> None:
        ws = list(aud.ctx.tile16_table[tid])
        ws[quad] = new_word
        aud.ctx.tile16_table[tid] = tuple(ws)  # type: ignore[assignment]

    def test_unfixed_unified_rom_catches_real_bridge_rail_and_bollard_snags(self) -> None:
        aud = coti.OverworldTileIntegrityAuditor(self.raw_unified, root=ROOT)
        self.assertTrue(aud.oosg.present)
        self.assertEqual(aud.tile_type_source, "compiled_rom")
        rep = aud.audit_maps(list(coti.SKY_MAPS))
        self.assertEqual(rep["error_count"], 12)
        self.assertEqual(rep["warning_count"], 0)
        codes = {f["code"] for f in rep["findings"]}
        self.assertEqual(codes, {"COL_MIXED_WALK_PIT_SNAG"})
        tids = {f["details"]["tile16"] for f in rep["findings"]}
        self.assertEqual(tids, {"0x317", "0x8EA", "0x8ED"})

    def test_fixed_unified_rom_passes_all_8_sky_maps_with_zero_errors_and_warnings(self) -> None:
        aud = coti.OverworldTileIntegrityAuditor(self.fixed_unified, root=ROOT)
        self.assertEqual(aud.tile_type_source, "compiled_rom")
        rep = aud.audit_maps(list(coti.SKY_MAPS))
        self.assertEqual(rep["error_count"], 0, rep["findings"])
        self.assertEqual(rep["warning_count"], 0, rep["findings"])
        m87 = next(m for m in rep["maps"] if m["map"] == "0x87")
        self.assertIn("unbeaten_87", m87["palette_states_checked"])
        self.assertIn("beaten_87", m87["palette_states_checked"])

    def test_fail_closed_unclaimed_oosg_world2_sheet(self) -> None:
        mut = bytearray(self.fixed_unified)
        # Zero OOSG WindowBank for World 2, sheet $DF (index = (2<<5) | 0 = 64)
        idx = (2 << 5) | (0xDF - self.oosg.window_base)
        mut[self.oosg.win_bank_pc + idx] = 0x00
        aud = coti.OverworldTileIntegrityAuditor(bytes(mut), root=ROOT)
        _s, findings = aud.audit_map(0x84)
        self.assertTrue(any(f.code == "OOSG_UNCLAIMED_SHEET" and f.severity == "ERROR" for f in findings))

    def test_fail_closed_oosg_world_excluded_sheet(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            manifest = Path(td) / "source_sprite_sheets.json"
            manifest.write_text(
                json.dumps({"sheets": [{"global_sheet_id": "0xDF", "worlds": ["light"]}]}),
                encoding="utf-8",
            )
            aud = coti.OverworldTileIntegrityAuditor(
                self.fixed_unified, root=ROOT, source_sheets_path=manifest
            )
            _s, findings = aud.audit_map(0x84)
            self.assertTrue(any(f.code == "OOSG_WORLD_EXCLUDED" and f.severity == "ERROR" for f in findings))

    def test_fail_closed_hud_row_0_and_1_palettes(self) -> None:
        aud = coti.OverworldTileIntegrityAuditor(self.fixed_unified, root=ROOT)
        # Corrupt placed Tile16 0xA7A on $84 quad 0 to forbidden HUD Row 1
        orig = aud.ctx.tile16_table[0xA7A][0]
        bad = (orig & ~(7 << 10)) | (1 << 10)
        self._set_tile16_quad(aud, 0xA7A, 0, bad)
        _s, findings = aud.audit_map(0x84)
        self.assertTrue(any(f.code == "PAL_HUD_ROW_FORBIDDEN" and f.severity == "ERROR" for f in findings))

    def test_fail_closed_zeroed_beaten_87_bank45_halfrow(self) -> None:
        mut = bytearray(self.fixed_unified)
        # Zero Row 7 HIGH of $87 Beaten Aux2 $2A (last 14 bytes of record $2A at $45:F900 + (0x2A-0x14)*42)
        aux2a_pc = coti.PC_OW_AUX_PAL_EXT + (0x2A - 0x14) * 42
        mut[aux2a_pc + 28:aux2a_pc + 42] = b"\x00" * 14
        aud = coti.OverworldTileIntegrityAuditor(bytes(mut), root=ROOT)
        _s, findings = aud.audit_map(0x87)
        self.assertTrue(
            any(
                f.code == "PAL_ZERO_HALFROW"
                and f.severity == "ERROR"
                and f.details.get("state") == "beaten_87"
                and f.details.get("row") == 7
                for f in findings
            ),
            findings,
        )

    def test_fail_closed_slot7_anim59_clobber(self) -> None:
        aud = coti.OverworldTileIntegrityAuditor(self.fixed_unified, root=ROOT)
        # Point a placed $84 Tile16 quad to Slot 7 local $05 (char $1C5) while anim=$59
        orig = aud.ctx.tile16_table[0xA7A][0]
        bad = (orig & ~0x1FF) | 0x1C5
        self._set_tile16_quad(aud, 0xA7A, 0, bad)
        _s, findings = aud.audit_map(0x84)
        self.assertTrue(any(f.code == "GFX_SLOT7_ANIM_CLOBBER" and f.severity == "ERROR" for f in findings))

    def test_fail_closed_blank_nonvoid_quad_on_sky(self) -> None:
        mut = bytearray(self.fixed_unified)
        aud0 = coti.OverworldTileIntegrityAuditor(self.fixed_unified, root=ROOT)
        chars_df, _ = aud0.decode_sheet(2, 0xDF)
        assert chars_df is not None
        blank_loc = next(i for i, c in enumerate(chars_df) if not any(c))
        ch = 0x0C0 + blank_loc
        mut[self.sky_pc + ch] = 0x00  # non-pit walkable
        aud = coti.OverworldTileIntegrityAuditor(bytes(mut), root=ROOT)
        orig = aud.ctx.tile16_table[0xA7A][0]
        bad = (orig & ~0x1FF) | ch
        self._set_tile16_quad(aud, 0xA7A, 0, bad)
        _s, findings = aud.audit_map(0x84)
        self.assertTrue(any(f.code == "GFX_BLANK_NONVOID_QUAD" and f.severity == "ERROR" for f in findings))

    def test_fail_closed_catalog_solid_wall_turned_walkable(self) -> None:
        mut = bytearray(self.fixed_unified)
        # Flip solid catalog SKY8C_SLIM_BOLLARD on $8C to 100% walkable $00 in SkyTileTypes_WestLanding
        aud0 = coti.OverworldTileIntegrityAuditor(self.fixed_unified, root=ROOT)
        g8c = aud0.ctx.screen_grid(0x8C)
        placed = {g8c[y][x] for y in range(32) for x in range(32)}
        target_tid = next(
            tid for tid in sorted(placed)
            if tid in aud0.catalog and aud0.catalog[tid].get("name", "") == "SKY8C_SLIM_BOLLARD"
        )
        ws = aud0.ctx.tile16_words(0x8C, target_tid)
        for w in ws:
            mut[self.west_pc + (w & 0x1FF)] = 0x00
        aud = coti.OverworldTileIntegrityAuditor(bytes(mut), root=ROOT)
        _s, findings = aud.audit_map(0x8C)
        self.assertTrue(any(f.code == "COL_CATALOG_ROLE_MISMATCH" and f.severity == "ERROR" for f in findings))

    def test_fail_closed_water_gfx_collision_mismatch(self) -> None:
        mut = bytearray(self.fixed_unified)
        # Corrupt vanilla OverworldTileTypes for animated deep-water char $1C0 -> $01 solid on $8A (Korok Cove SE)
        mut[0x071459 + 0x1C0] = 0x01
        aud = coti.OverworldTileIntegrityAuditor(bytes(mut), root=ROOT)
        _s, findings = aud.audit_map(0x8A)
        self.assertTrue(any(f.code == "COL_WATER_GFX_MISMATCH" and f.severity == "ERROR" for f in findings))

    def test_ff_pool_default_gfx_groups_resolution_on_korok_cove(self) -> None:
        aud = coti.OverworldTileIntegrityAuditor(self.fixed_unified, root=ROOT)
        gfx, anim = aud.resolve_map_gfx(0x81)
        self.assertEqual(anim, 0x5B)
        # Slot 6 ($FF in Korok Cove) must resolve cleanly to $3E via Pool_DefaultGFXGroups
        self.assertEqual(gfx[6], 0x3E)
        s8a, f8a = aud.audit_map(0x8A)
        self.assertEqual(s8a["errors"], 0, f8a)

    @unittest.skipUnless(FIXED_ROM.is_file(), "Scratch fixed ROM not built")
    def test_cli_exit_zero_on_fixed_sky_rom(self) -> None:
        rc = coti.main(["--rom", str(FIXED_ROM), "--region", "sky", "--strict-warnings"])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
