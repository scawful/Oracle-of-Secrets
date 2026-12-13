#!/usr/bin/env python3
"""Targeted tests for Beta 3 Group 1b Shrine of Wisdom (0x00CA..0x007A) fixes:
  1. Keeper 0xB8 (!Statis=01 -> $0DB44C+$B8 bit 6 set) so tag1=0x0A clears in 0x009A
     without breaking D4Zora_Prep / D4Refuge_Prep overrides or Flippers ($1E) grant.
  2. s1_shrine_wisdom Carpet Trim char $077 tile_type=0x00 (walkable floor) in
     build_wave2b_dungeon_kits.py, s1_shrine_wisdom.kit.json, s1_shrine_wisdom.words.json,
     and compiled 65816 WallSel_SyncStyleTileAttr ($7EFE77 == $00 for Room $009A).
  3. Spriteset / enemy-sheet compatibility rules and built-ROM verification when
     OOS_TEST_ROM is set (0 mismatches on 0x00CA..0x007A, 0x00CA doorway clear,
     shared global SpriteBlockset rows $6C/$72 untouched for non-Shrine dungeons).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
BUILD_SCRIPTS = ROOT / "Scripts" / "Build"
TOOLS_SCRIPTS = ROOT / "Scripts" / "Tools"
GEN_SCRIPTS = ROOT / "Scripts" / "Generate"
for _p in (ROOT, TESTS_DIR, BUILD_SCRIPTS, TOOLS_SCRIPTS, GEN_SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import check_sprite_sheet_compat as compat  # noqa: E402
from dungeon_room_layout import RoomLayout  # noqa: E402
import scene_intent_common as sic  # noqa: E402
from test_wsr3_dfr1_unification import Cpu, Fixture, _run_call, _snes_to_pc  # noqa: E402
from _lakesnes_cache import load_lakesnes_lib  # noqa: E402

SHRINE_ROOMS = (0x00CA, 0x00BA, 0x00AA, 0x009A, 0x008A, 0x007A)
SPRITE_PROPS5_SNES = 0x0DB44C


def _run_asar(asar: str, asm_path: Path, rom_path: Path, sym_path: Path | None = None) -> subprocess.CompletedProcess[str]:
    cmd = [asar, "--no-title-check"]
    if sym_path is not None:
        cmd.extend(["--symbols=wla", f"--symbols-path={sym_path}"])
    cmd.extend([f"-I{ROOT}", str(asm_path), str(rom_path)])
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)


def _parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


ZORA_PRINCESS_HARNESS_ASM = r"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_ITEMS = 0
!SPECIAL_OVERWORLD_NATIVE = 0
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

ROOM        = $A0
INDOORS     = $7E001B

D4Refuge_IsActor                = $30FE40
D4Refuge_Prep                   = $30FE48
D4Zora_IsRescueActor            = $30FE50
D4Zora_Prep                     = $30FE58
Sprite_CheckActive              = $30FE00
Link_ReceiveItem                = $30FE6C
EonJabu_PrepareVillageActor     = $30FE88
SeaZoraCast_PrepHook            = $30FE8C
Sprite_Zora_Long                = $30FE90
NewMainSprFunction              = $30FE94
NewSprPrepFunction              = $30FE98
NewSprRoutinesLong              = $30E000
NewSprPrepRoutinesLong          = $30E800

org $30FE00 : CLC : RTL
org $30FE40 : CLC : RTL
org $30FE48 : RTL
org $30FE50 : CLC : RTL
org $30FE58 : RTL
org $30FE6C : RTL
org $30FE88 : CLC : RTL
org $30FE8C : CLC : RTL
org $30FE90 : RTL
org $30FE94 : RTL
org $30FE98 : RTL

org $2C8000
incsrc "Sprites/NPCs/zora_princess.asm"
"""


class ShrineWisdomSourceAndCpuTests(unittest.TestCase):
    def test_only_indoor_shrine_keeper_is_exempt_from_room_clear(self) -> None:
        # Keep D4 explicit SprHitbox overrides and Room $009A Flippers grant intact.
        d4_text = (ROOT / "Sprites/Bosses/d4_pressure_warden.asm").read_text(encoding="utf-8")
        self.assertIn("D4Zora_Prep:", d4_text)
        self.assertIn("D4Refuge_Prep:", d4_text)
        self.assertIn("LDA.b #$42 : STA.w SprHitbox, X", d4_text)
        self.assertIn("LDA.b #$43 : STA.w SprHitbox, X", d4_text)

        zora_text = (ROOT / "Sprites/NPCs/zora.asm").read_text(encoding="utf-8")
        self.assertIn("CMP.w #$009A", zora_text)
        self.assertIn("LDY.b #$1E", zora_text)

        # Run the assembled prep with the unrelated actor dispatchers stubbed.
        asar = shutil.which("asar")
        self.assertIsNotNone(asar, "asar binary required")
        with tempfile.TemporaryDirectory(prefix="oos-shrine-zp-") as tmp:
            td = Path(tmp)
            rom_path = td / "zp.sfc"
            asm_path = td / "main.asm"
            rom_path.write_bytes(bytearray(0x200000))
            asm_path.write_text(ZORA_PRINCESS_HARNESS_ASM, encoding="utf-8")
            sym_path = td / "zp.sym"
            res = _run_asar(asar, asm_path, rom_path, sym_path)
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            rom = rom_path.read_bytes()
            default = rom[_snes_to_pc(SPRITE_PROPS5_SNES) + 0xB8]
            self.assertEqual(default, 0x02)
            labels = _parse_sym(sym_path)
            lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
            self.assertIsNotNone(lib)
            slot = 4
            for room, indoors, subtype, exempt in (
                (0x009A, 1, 0, True),
                (0x009A, 0, 0, False),
                (0x019A, 1, 0, False),
                (0x00AA, 1, 0, False),
                (0x009A, 1, 1, False),
                (0x0145, 1, 0x0C, False),
            ):
                with self.subTest(room=room, indoors=indoors, subtype=subtype):
                    fx = Fixture(lib, rom, labels)
                    fx.put(0x001B, indoors)
                    fx.put(0x00A0, room & 0xFF)
                    fx.put(0x00A1, room >> 8)
                    fx.put(0x0E30 + slot, subtype)
                    # Include a non-default bit to catch a clobbered hitbox.
                    initial = default | 0x20
                    fx.put(0x0F60 + slot, initial)
                    _run_call(fx, "Sprite_ZoraPrincess_Prep", x=slot)
                    self.assertEqual(fx.get(0x0F60 + slot), initial | (0x40 if exempt else 0))
                    self.assertEqual(fx.cpu.x, slot)

    def test_shrine_keeper_survives_zora_mask_while_other_placements_despawn(self) -> None:
        """Room $009A indoor Shrine Keeper (subtype 0) stays alive after Zora Mask ($7EF302=1),
        while other non-dedicated $B8 placements keep their existing despawn behavior."""
        asar = shutil.which("asar")
        self.assertIsNotNone(asar, "asar binary required")
        lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        self.assertIsNotNone(lib, "LakeSnes C CPU library required")

        harness = ZORA_PRINCESS_HARNESS_ASM.replace(
            "org $2C8000",
            "!SEA_ZORA_CAST_NMI_UPLOAD = 1\norg $2C8000",
        )
        with tempfile.TemporaryDirectory(prefix="oos-shrine-zp-mask-") as tmp:
            td = Path(tmp)
            rom_path = td / "zp.sfc"
            asm_path = td / "main.asm"
            sym_path = td / "zp.sym"
            rom_path.write_bytes(bytearray(0x200000))
            asm_path.write_text(harness, encoding="utf-8")
            res = _run_asar(asar, asm_path, rom_path, sym_path)
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            rom = rom_path.read_bytes()
            default = rom[_snes_to_pc(SPRITE_PROPS5_SNES) + 0xB8]
            self.assertEqual(default, 0x02)
            labels = _parse_sym(sym_path)
            slot = 4
            initial_hitbox = default | 0x20

            cases = (
                # Example (regression fix): indoor Room $009A Keeper survives $7EF302=1.
                (0x009A, 1, 0, 0, 0x09, True, True),
                (0x009A, 1, 0, 1, 0x09, True, True),
                # Controls: non-Keeper placements reaching .not_refuge_d4 despawn on $7EF302=1.
                (0x009A, 0, 0, 0, 0x09, False, True),
                (0x009A, 0, 0, 1, 0x00, False, True),
                (0x019A, 1, 0, 0, 0x09, False, True),
                (0x019A, 1, 0, 1, 0x00, False, True),
                (0x00AA, 1, 0, 0, 0x09, False, True),
                (0x00AA, 1, 0, 1, 0x00, False, True),
                (0x009A, 1, 1, 0, 0x09, False, True),
                (0x009A, 1, 1, 1, 0x00, False, True),
                (0x0145, 1, 0x0C, 0, 0x09, False, True),
                (0x0145, 1, 0x0C, 1, 0x00, False, True),
                # Control: legacy Room $0105 Princess always despawns via early RTL.
                (0x0105, 1, 0, 0, 0x00, False, False),
                (0x0105, 1, 0, 1, 0x00, False, False),
            )
            for room, indoors, subtype, mask_done, exp_state, exp_exempt, runs_tail in cases:
                with self.subTest(room=hex(room), indoors=indoors, subtype=subtype, mask_done=mask_done):
                    fx = Fixture(lib, rom, labels)
                    try:
                        fx.cpu.db = 0x7E
                        fx.put(0x001B, indoors)
                        fx.put(0x00A0, room & 0xFF)
                        fx.put(0x00A1, room >> 8)
                        fx.put(0x0E30 + slot, subtype)
                        fx.put(0x0DD0 + slot, 0x09)
                        fx.put(0x0F60 + slot, initial_hitbox)
                        fx.put(0x0CAA + slot, 0xAA)
                        fx.put(0x0B6B + slot, 0x55)
                        fx.put(0x0EB0 + slot, 0x77)
                        fx.put(0x7EF302, mask_done)
                        _run_call(fx, "Sprite_ZoraPrincess_Prep", x=slot)
                        self.assertEqual(fx.get(0x0DD0 + slot), exp_state)
                        self.assertEqual(
                            fx.get(0x0F60 + slot),
                            initial_hitbox | (0x40 if exp_exempt else 0),
                        )
                        if runs_tail:
                            self.assertEqual(fx.get(0x0CAA + slot), 0x00)
                            self.assertEqual(fx.get(0x0B6B + slot), 0x00)
                            self.assertEqual(fx.get(0x0EB0 + slot), 0x00)
                        self.assertEqual(fx.cpu.x, slot)
                        self.assertEqual(fx.cpu.db, 0x7E)
                        self.assertTrue(fx.cpu.mf)
                        self.assertTrue(fx.cpu.xf)
                        self.assertEqual(fx.bad_writes, [])
                    finally:
                        fx.close()

            # Control: EonJabu_PrepareVillageActor (C=1) still branches across the
            # reordered block to .doesnt_have_mask and keeps Eon actors alive post-Mask.
            eon_pc = _snes_to_pc(0x30FE88)
            self.assertEqual(rom[eon_pc], 0x18)
            rom_eon = bytearray(rom)
            rom_eon[eon_pc] = 0x38  # SEC
            fx = Fixture(lib, bytes(rom_eon), labels)
            try:
                fx.cpu.db = 0x7E
                fx.put(0x001B, 0)
                fx.put(0x00A0, 0x7D)
                fx.put(0x00A1, 0x00)
                fx.put(0x0E30 + slot, 0)
                fx.put(0x0DD0 + slot, 0x09)
                fx.put(0x0F60 + slot, initial_hitbox)
                fx.put(0x0CAA + slot, 0xAA)
                fx.put(0x0B6B + slot, 0x55)
                fx.put(0x0EB0 + slot, 0x77)
                fx.put(0x7EF302, 1)
                _run_call(fx, "Sprite_ZoraPrincess_Prep", x=slot)
                self.assertEqual(fx.get(0x0DD0 + slot), 0x09)
                self.assertEqual(fx.get(0x0F60 + slot), initial_hitbox)
                self.assertEqual(fx.get(0x0CAA + slot), 0x00)
                self.assertEqual(fx.get(0x0B6B + slot), 0x00)
                self.assertEqual(fx.get(0x0EB0 + slot), 0x00)
                self.assertEqual(fx.cpu.x, slot)
                self.assertEqual(fx.cpu.db, 0x7E)
                self.assertTrue(fx.cpu.mf)
                self.assertTrue(fx.cpu.xf)
                self.assertEqual(fx.bad_writes, [])
            finally:
                fx.close()

    def test_s1_shrine_wisdom_trim_char_077_walkable_in_kit_and_65816(self) -> None:
        # Master's carpet repair (099bcd67b) passes the carpet trim tile so the
        # generator types it as floor; the kit/words/CPU checks below are the contract.
        gen_text = (ROOT / "Scripts/Generate/build_wave2b_dungeon_kits.py").read_text(encoding="utf-8")
        self.assertRegex(
            gen_text,
            r"(?s)s1_words\s*=\s*_build_walls_for_kit\(.{0,200}?trim_tile(_type)?=",
        )

        kit_data = json.loads((ROOT / "Dungeons/Data/kits/s1_shrine_wisdom.kit.json").read_text(encoding="utf-8"))
        self.assertEqual(
            kit_data["tile_types"].get("077"),
            "0x00",
            "Char $077 (0x034/0x071 Carpet Trim) must be walkable 0x00",
        )

        words_data = json.loads(
            (ROOT / "Dungeons/Data/wall_profiles/s1_shrine_wisdom.words.json").read_text(encoding="utf-8")
        )
        words = words_data["classes"]
        self.assertEqual(words["034"], ["$1477"])
        self.assertEqual(words["071"], ["$1477"])
        for obj_key, vals in words.items():
            if obj_key in ("034", "071"):
                continue
            for v in vals:
                char_idx = int(v.lstrip("$"), 16) & 0x03FF
                self.assertNotEqual(char_idx, 0x077, f"Unexpected $077 usage in s1 object {obj_key}: {v}")

        # Compile wall_profiles.asm standalone and execute WallSel_SyncStyleTileAttr for Room $009A.
        asar = shutil.which("asar")
        self.assertIsNotNone(asar, "asar binary required to verify compiled WallSel_SyncStyleTileAttr")
        lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        self.assertIsNotNone(lib, "LakeSnes C CPU library required")
        with tempfile.TemporaryDirectory(prefix="oos-shrine-wp-") as tmp:
            td = Path(tmp)
            rom_path = td / "wp.sfc"
            sym_path = td / "wp.sym"
            asm_path = td / "main.asm"
            rom_path.write_bytes(bytearray(0x280000))
            asm_path.write_text(
                'lorom\n'
                'WallSel_RowRemapTable = $44F000\n'
                'WallSel_SyncRemapTable = $44F010\n'
                'WallSel_ExpandedPalTable = $44F020\n'
                'WallSel_SyncStreamTable = $44F030\n'
                'WallSel_DoorFrameStyleTable = $44F040\n'
                'org $448000\n'
                'incsrc "Dungeons/Data/wall_profiles/wall_profiles.asm"\n',
                encoding="utf-8",
            )
            res = _run_asar(asar, asm_path, rom_path, sym_path)
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            syms = _parse_sym(sym_path)
            fx = Fixture(lib, rom_path.read_bytes(), syms)
            for i in range(0x100):
                fx.put(0x7EFE00 + i, 0xAA)
            fx.put(0x7E00A0, 0x9A)
            fx.put(0x7E00A1, 0x00)
            _run_call(fx, "WallSel_SyncStyleTileAttr", a=0x9A, m8=True, x8=True)
            self.assertEqual(
                fx.get(0x7EFE77),
                0x00,
                f"Expected $7EFE77 == $00 for Shrine room $009A, got 0x{fx.get(0x7EFE77):02X}",
            )
            self.assertEqual(fx.get(0x7EFE01), 0x01, "Expected wall char $7EFE01 to remain solid $01")

    def test_shrine_spriteset_rule_safety(self) -> None:
        # Spritesets 0x2C (eff 0x6C) and 0x32 (eff 0x72) use 0x92/0x91/0x95 in slots 0..2;
        # RedBari (0x23) and BlueBari (0x24) use slot 0 0x92, WaterBug (0x81) uses slot 2 0x95,
        # SeaUrchin (0xAE) and Keeper (0xB8) use slot 3 0xC9, CrystalSwitch (0x1E) uses slot 3 0xC5.
        for sid, expected_slot, expected_sheet in (
            (0x23, 0, 0x92),
            (0x24, 0, 0x92),
            (0x81, 2, 0x95),
            (0xAE, 3, 0xC9),
            (0xB8, 3, 0xC9),
            (0x1E, 3, 0xC5),
        ):
            rule = compat.SPRITE_SHEET_RULES[sid]
            self.assertEqual(rule["slot"], expected_slot)
            self.assertIn(expected_sheet, rule["sheets"])

    def test_keeper_post_flippers_dialogue_never_shows_1a5(self) -> None:
        """Room $009A Shrine of Wisdom Keeper: gifts Flippers ($022E -> $1E),
        then shows $01A4 (pre-D4) or $01A6 (post-D4) even when side-facing
        (SprAction != 0), never falling through to $01A5 ('You can't swim')."""
        asar = shutil.which("asar")
        self.assertIsNotNone(asar, "asar binary required")
        lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        self.assertIsNotNone(lib, "LakeSnes C CPU library required")

        harness = r"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_ITEMS = 0
!SPECIAL_OVERWORLD_NATIVE = 0
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

ROOM      = $A0
INDOORS   = $7E001B
WORLDFLAG = $7E040C

D4Refuge_IsActor          = $30FE00
D4Refuge_Long             = $30FE08
D4Zora_IsRescueActor      = $30FE10
D4Zora_Long               = $30FE18
LyraTempleZora_IsActor    = $30FE20
LyraTempleZora_Draw       = $30FE28
EonJabu_Route             = $30FE30
Sprite_CheckActive        = $30FE4C

; Spy stubs: record last message ID in $7E1E00..$7E1E01 and received item in $7E1E02.
org $30FE00 : CLC : RTL
org $30FE08 : RTL
org $30FE10 : CLC : RTL
org $30FE18 : RTL
org $30FE20 : CLC : RTL
org $30FE28 : CLC : RTL
org $30FE30 : CLC : RTL
org $30FE4C : SEC : RTL

org $05E1A7 ; Sprite_ShowSolicitedMessageIfPlayerFacing
  STA.l $7E1E00
  TYA : STA.l $7E1E01
  SEC
  RTL

org $30FE6C
Link_ReceiveItem:
  TYA : STA.l $7E1E02
  RTL

org $2C8000
Sprite_ZoraPrincess_Draw: RTS
Sprite_ZoraPrincess_Main: RTS
Sprite_EonZora_Draw: RTS
Sprite_EonZora_Main: RTS
Sprite_EonZoraElder_Draw: RTS
Sprite_EonZoraElder_Main: RTS
incsrc "Sprites/NPCs/zora.asm"

Call_Zora_HandleDialogue:
  PHB : PHK : PLB
  JSR Zora_HandleDialogue
  PLB : RTL
"""
        with tempfile.TemporaryDirectory(prefix="oos-shrine-keeper-") as tmp:
            td = Path(tmp)
            rom_path = td / "keeper.sfc"
            sym_path = td / "keeper.sym"
            asm_path = td / "main.asm"
            rom_path.write_bytes(bytearray(0x200000))
            asm_path.write_text(harness, encoding="utf-8")
            res = _run_asar(asar, asm_path, rom_path, sym_path)
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            rom = rom_path.read_bytes()
            syms = _parse_sym(sym_path)
            slot = 3

            # 1) Pre-Flippers in $009A: shows $022E and sets SprMiscE=1.
            fx = Fixture(lib, rom, syms)
            fx.put(0x7E001B, 1)
            fx.put(0x7E00A0, 0x9A)
            fx.put(0x7E00A1, 0x00)
            fx.put(0x7EF356, 0x00)  # Flippers = 0
            fx.put(0x7E0D80 + slot, 0x01)  # SprAction = 1 (side-facing)
            _run_call(fx, "Call_Zora_HandleDialogue", x=slot, m8=True, x8=True)
            msg = fx.get(0x7E1E00) | (fx.get(0x7E1E01) << 8)
            self.assertEqual(msg, 0x022E, f"Expected $022E pre-Flippers, got ${msg:04X}")
            self.assertEqual(fx.get(0x7E0EB0 + slot), 0x01, "Expected SprMiscE=1 pending gift")

            # 2) Next active frame: grants Flippers ($1E) and clears SprMiscE.
            fx.calls.clear()
            _run_call(fx, "Call_Zora_HandleDialogue", x=slot, m8=True, x8=True)
            self.assertIn("Link_ReceiveItem", fx.calls, "Expected Link_ReceiveItem called")
            self.assertEqual(fx.cpu.y, 0x1E, "Expected Flippers item ID $1E in Y")
            self.assertEqual(fx.get(0x7E0EB0 + slot), 0x00, "Expected SprMiscE cleared")

            # 3) Post-Flippers in $009A, side-facing (SprAction=1), pre-D4: $01A4 (never $01A5).
            fx.put(0x7EF356, 0x01)  # Flippers = 1
            fx.put(0x7EF37A, 0x00)  # Crystals = 0
            fx.put(0x7E0D80 + slot, 0x01)  # SprAction = 1 (side-facing)
            fx.put(0x7E1E00, 0x00); fx.put(0x7E1E01, 0x00)
            _run_call(fx, "Call_Zora_HandleDialogue", x=slot, m8=True, x8=True)
            msg = fx.get(0x7E1E00) | (fx.get(0x7E1E01) << 8)
            self.assertEqual(msg, 0x01A4, f"Expected $01A4 post-Flippers pre-D4, got ${msg:04X}")

            # 4) Post-Flippers in $009A, side-facing (SprAction=2), post-D4: $01A6.
            fx.put(0x7EF37A, 0x20)  # Crystals bit 5 (D4)
            fx.put(0x7E0D80 + slot, 0x02)  # SprAction = 2 (side-facing)
            fx.put(0x7E1E00, 0x00); fx.put(0x7E1E01, 0x00)
            _run_call(fx, "Call_Zora_HandleDialogue", x=slot, m8=True, x8=True)
            msg = fx.get(0x7E1E00) | (fx.get(0x7E1E01) << 8)
            self.assertEqual(msg, 0x01A6, f"Expected $01A6 post-Flippers post-D4, got ${msg:04X}")


class ShrineBuiltRomTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("OOS_TEST_ROM"), "Set OOS_TEST_ROM to verify a built Shrine ROM")
    def test_built_rom_shrine_contracts(self) -> None:
        rom_path = Path(os.environ["OOS_TEST_ROM"])
        rom = rom_path.read_bytes()

        # 1) Other $B8 actors retain the ordinary default hitbox and clear behavior.
        prop5 = rom[_snes_to_pc(SPRITE_PROPS5_SNES) + 0xB8]
        self.assertEqual(prop5, 0x02)

        # 2) Global SpriteBlocksets $6C (ss 0x2C) and $72 (ss 0x32) unchanged.
        self.assertEqual(compat.decode_sprite_blockset(rom, 0x6C), [0x92, 0x91, 0x95, 0xC5])
        self.assertEqual(compat.decode_sprite_blockset(rom, 0x72), [0xB0, 0x82, 0x95, 0xC9])  # Booki split 4d588a70a: Booki $B0, Pols Voice $82

        # 3) Shrine rooms 0x00CA..0x007A spritesets and exclusive usage of 0x2C / 0x32.
        layout = RoomLayout.read(rom)
        expected_ss = {0x00CA: 0x32, 0x00BA: 0x2C, 0x00AA: 0x2C, 0x009A: 0x32, 0x008A: 0x33, 0x007A: 0x32}  # 0x33: Booki split 4d588a70a
        for rid in range(layout.count):
            rh = sic.read_room_header(rom, rid, layout)
            if not rh:
                continue
            if rid in expected_ss:
                self.assertEqual(rh["spriteset"], expected_ss[rid], f"Room 0x{rid:04X} wrong spriteset")
            else:
                self.assertNotIn(
                    rh["spriteset"],
                    (0x2C, 0x32),
                    f"Non-Shrine room 0x{rid:04X} uses Shrine spriteset 0x{rh['spriteset']:02X}",
                )

        # 4) Zero Shrine sprite compat findings across 0x00CA..0x007A.
        report = compat.scan_rom_sprite_compat(rom)
        shrine_hex = {f"0x{r:04X}" for r in SHRINE_ROOMS}
        shrine_mismatches = [m for m in report["dungeon_sheet_mismatches"] if m.get("room_id") in shrine_hex]
        self.assertEqual(shrine_mismatches, [], f"Expected 0 Shrine mismatches, got: {shrine_mismatches}")

        # 5) 0x00CA Carpet Trim (0x034) south doorway corridor (x=27..36, y=49..54) is clear via z3ed.
        z3ed = shutil.which("z3ed")
        self.assertIsNotNone(z3ed, "z3ed required for object extents check")
        out = subprocess.run(
            [z3ed, "dungeon-object-extents", "--room=0x00CA", f"--rom={rom_path}", "--format=json"],
            capture_output=True,
            text=True,
            check=True,
        )
        objs = json.loads(out.stdout[out.stdout.find("{"):])["Dungeon Object Extents"]["objects"]
        south_trims = [o for o in objs if o["id_hex"] == "0x034" and 49 <= o["y"] <= 54]
        for o in south_trims:
            x0, x1 = o["x"], o["x"] + o["w"] - 1
            self.assertTrue(
                x1 < 27 or x0 > 36,
                f"0x00CA 0x034 object still overlaps south doorway x=27..36: {o}",
            )

        # 6) 0x00BA Small Key chest (0x24) is directly reachable without layer=1 water blocks (tag1=0).
        rh_ba = sic.read_room_header(rom, 0x00BA, layout)
        self.assertIsNotNone(rh_ba)
        self.assertEqual(rh_ba["tag1"], 0, f"Expected 0x00BA tag1=0, got {rh_ba['tag1']}")

        # 7) 0x00AA Big Key chest (0x32): tag1=50 and zero unkillable 0x26 Hardhat Beetles (4x Baris + 2x Moldorm).
        rh_aa = sic.read_room_header(rom, 0x00AA, layout)
        self.assertIsNotNone(rh_aa)
        self.assertEqual(rh_aa["tag1"], 50, f"Expected 0x00AA tag1=50, got {rh_aa['tag1']}")
        aa_spr_out = subprocess.run(
            [z3ed, "dungeon-list-sprites", "--room=0x00AA", f"--rom={rom_path}", "--format=json"],
            capture_output=True,
            text=True,
            check=True,
        )
        aa_sprs = json.loads(aa_spr_out.stdout[aa_spr_out.stdout.find("{"):])["Dungeon Room Sprites"]["sprites"]
        self.assertEqual(
            [s for s in aa_sprs if s["sprite_id"].lower() == "0x26"],
            [],
            f"Unkillable 0x26 Hardhat Beetles still present in 0x00AA: {aa_sprs}",
        )
        self.assertEqual(len([s for s in aa_sprs if s["sprite_id"].lower() in ("0x23", "0x24")]), 4)

        # 8) 0x008A alternating peg puzzle fixed: PegSwitch kept at (24,14) and y=21 pegs Orange (0x0FD3).
        #    The switch is hit from the east shelf. An arrow from the Middle Island stops at the
        #    island-rim $01 (col 37); the custom-collision arrow lane for it was reverted
        #    (scawful 2026-12-14), so room 0x8A has no custom collision.
        spr8a_out = subprocess.run(
            [z3ed, "dungeon-list-sprites", "--room=0x008A", f"--rom={rom_path}", "--format=json"],
            capture_output=True,
            text=True,
            check=True,
        )
        spr8a = json.loads(spr8a_out.stdout[spr8a_out.stdout.find("{"):])["Dungeon Room Sprites"]["sprites"]
        peg_coords = {(s["x"], s["y"]) for s in spr8a if s["sprite_id"].lower() == "0x1e"}
        self.assertIn((3, 11), peg_coords)
        self.assertIn((24, 14), peg_coords)

        obj8a_out = subprocess.run(
            [z3ed, "dungeon-list-objects", "--room=0x008A", f"--rom={rom_path}", "--format=json"],
            capture_output=True,
            text=True,
            check=True,
        )
        obj8a = json.loads(obj8a_out.stdout[obj8a_out.stdout.find("{"):])["Dungeon Room Objects"]["objects"]
        y21_pegs = {(o["x"], o["y"]): o["id_hex"].upper() for o in obj8a if o["y"] == 21 and o["x"] in (13, 41) and o["id_hex"].upper() in ("0X0FD2", "0X0FD3")}
        self.assertEqual(y21_pegs, {(13, 21): "0X0FD3", (41, 21): "0X0FD3"})

        # 9) 0x00CA Compass (0x25) chest (31,41) is accessible without Kill-All gate against unreachable 0x81/0xAE (tag2=0).
        rh_ca = sic.read_room_header(rom, 0x00CA, layout)
        self.assertIsNotNone(rh_ca)
        self.assertEqual(rh_ca["tag2"], 0, f"Expected 0x00CA tag2=0, got {rh_ca['tag2']}")


if __name__ == "__main__":
    unittest.main()
